package com.weenas.castbay.service.desktop

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import com.weenas.castbay.service.MdnsResponder
import com.weenas.castbay.service.MdnsService
import com.weenas.castbay.service.ReceiverSettings
import com.weenas.castbay.util.Diagnostics
import com.weenas.castbay.util.Log

/** Publishes the `_castbay._tcp` service desktop senders browse for (desktop/docs/protocol.md, section 2). */
class LinkDiscovery(context: Context) {
    private val appContext = context.applicationContext
    private val nsdManager = appContext.getSystemService(Context.NSD_SERVICE) as NsdManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private var registrationListener: NsdManager.RegistrationListener? = null
    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private val responder = MdnsResponder(appContext)
    private var own: Pair<String, MdnsService>? = null
    private var generation = 0
    private var expectedServiceName: String? = null
    private var expectedPort = 0
    private var expectedReceiverId = ""
    private var resolving = false
    private var fallbackPending = false
    @Volatile private var registered = false
    @Volatile private var verification = LinkDiscoveryVerification.State.REGISTERING

    @Synchronized
    fun start(name: String, port: Int, receiverId: String, settings: ReceiverSettings) {
        stop()
        val currentGeneration = ++generation
        val displayName = name.trim().ifBlank { "CastBay" }.take(60)
        val attributes = linkedMapOf(
            "v" to LinkProtocol.VERSION.toString(),
            "id" to receiverId,
            "name" to displayName,
            "pair" to pairMode(settings),
            // So a sender's list can tell receivers apart (two with the same name): the TV's model and the app's version.
            "model" to android.os.Build.MODEL.take(40),
            "app" to com.weenas.castbay.util.AppVersion.name(appContext).take(20)
        )
        if (settings.requiredPassword().isNotEmpty()) attributes["pw"] = "1"
        own = "castbay-" + receiverId.takeLast(6).lowercase() to MdnsService(TYPE, displayName, port, attributes)
        expectedServiceName = displayName
        expectedPort = port
        expectedReceiverId = receiverId
        registered = false
        fallbackPending = false
        verification = LinkDiscoveryVerification.State.REGISTERING

        if (com.weenas.castbay.BuildConfig.DEBUG &&
            appContext.getSharedPreferences("airplay_identity", Context.MODE_PRIVATE).getBoolean("force_own_mdns", false)
        ) {
            beginFallback("forced for testing")
            return
        }

        val info = NsdServiceInfo().apply {
            serviceName = displayName
            serviceType = TYPE
            this.port = port
            attributes.forEach { (key, value) -> setAttribute(key, value) }
        }
        val registration = object : NsdManager.RegistrationListener {
            override fun onServiceRegistered(serviceInfo: NsdServiceInfo) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration || fallbackPending || responder.running) {
                        record("Ignored late NsdManager registration success")
                        runCatching { nsdManager.unregisterService(this) }
                        return
                    }
                    registered = true
                    expectedServiceName = serviceInfo.serviceName
                    verification = LinkDiscoveryVerification.transition(
                        verification,
                        LinkDiscoveryVerification.Event.REGISTRATION_SUCCEEDED
                    )
                    record("NsdManager registration callback succeeded for $TYPE on port $port")
                    startSelfDiscovery(currentGeneration)
                }
            }

            override fun onRegistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration) return
                    Log.w(TAG, "Could not register $TYPE (code $errorCode)")
                    record("NsdManager registration callback failed for $TYPE (code $errorCode)")
                    verification = LinkDiscoveryVerification.transition(
                        verification,
                        LinkDiscoveryVerification.Event.REGISTRATION_FAILED
                    )
                    beginFallback("NsdManager registration failed (code $errorCode)")
                }
            }

            override fun onServiceUnregistered(serviceInfo: NsdServiceInfo) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration) return
                    registered = false
                    if (registrationListener === this) registrationListener = null
                    record("NsdManager unregistered $TYPE")
                    if (fallbackPending) finishFallback(currentGeneration)
                }
            }

            override fun onUnregistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration) return
                    Log.w(TAG, "Could not unregister $TYPE (code $errorCode)")
                    record("NsdManager unregistration callback failed for $TYPE (code $errorCode)")
                    if (fallbackPending) finishFallback(currentGeneration)
                }
            }
        }

        try {
            nsdManager.registerService(info, NsdManager.PROTOCOL_DNS_SD, registration)
            registrationListener = registration
            record("Requested NsdManager registration for $TYPE on port $port")
            postForGeneration(currentGeneration, REGISTRATION_TIMEOUT_MS) {
                if (verification == LinkDiscoveryVerification.State.REGISTERING) {
                    record("NsdManager registration watchdog expired")
                    beginFallback("NsdManager registration timed out")
                }
            }
        } catch (error: Exception) {
            Log.w(TAG, "Could not register $TYPE", error)
            record("NsdManager registration threw ${error.javaClass.simpleName}")
            verification = LinkDiscoveryVerification.transition(
                verification,
                LinkDiscoveryVerification.Event.REGISTRATION_FAILED
            )
            beginFallback("NsdManager registration threw ${error.javaClass.simpleName}")
        }
    }

    @Synchronized
    private fun startSelfDiscovery(currentGeneration: Int) {
        if (generation != currentGeneration || verification != LinkDiscoveryVerification.State.VERIFYING) return
        postForGeneration(currentGeneration, SELF_DISCOVERY_TIMEOUT_MS) {
            if (verification == LinkDiscoveryVerification.State.VERIFYING) {
                record("NsdManager self-discovery timed out without finding this receiver")
                verification = LinkDiscoveryVerification.transition(
                    verification,
                    LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
                )
                beginFallback("self-discovery timed out")
            }
        }

        val discovery = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {
                synchronized(this@LinkDiscovery) {
                    if (generation == currentGeneration) record("NsdManager self-discovery started for $serviceType")
                }
            }

            override fun onServiceFound(serviceInfo: NsdServiceInfo) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration || resolving || verification != LinkDiscoveryVerification.State.VERIFYING) return
                    if (!LinkDiscoveryVerification.matchesCandidate(
                            expectedServiceName,
                            TYPE,
                            serviceInfo.serviceName,
                            serviceInfo.serviceType
                        )
                    ) return
                    resolving = true
                    record("NsdManager self-discovery found a matching candidate; resolving")
                    try {
                        nsdManager.resolveService(serviceInfo, object : NsdManager.ResolveListener {
                            override fun onServiceResolved(resolved: NsdServiceInfo) {
                                synchronized(this@LinkDiscovery) {
                                    if (generation != currentGeneration) return
                                    resolving = false
                                    val matches = LinkDiscoveryVerification.matchesResolved(
                                        expectedServiceName,
                                        TYPE,
                                        expectedPort,
                                        expectedReceiverId,
                                        resolved.serviceName,
                                        resolved.serviceType,
                                        resolved.port,
                                        resolved.attributes
                                    )
                                    if (matches) {
                                        verification = LinkDiscoveryVerification.transition(
                                            verification,
                                            LinkDiscoveryVerification.Event.SELF_SERVICE_FOUND
                                        )
                                        removeCallbacks(currentGeneration)
                                        stopSelfDiscovery(currentGeneration)
                                        registered = true
                                        record("NsdManager self-check passed for $TYPE on port ${resolved.port}")
                                    } else {
                                        record("NsdManager self-check resolved a candidate that did not match this receiver")
                                    }
                                }
                            }

                            override fun onResolveFailed(failed: NsdServiceInfo, errorCode: Int) {
                                synchronized(this@LinkDiscovery) {
                                    if (generation != currentGeneration) return
                                    resolving = false
                                    record("NsdManager self-check resolve failed (code $errorCode)")
                                }
                            }
                        })
                    } catch (error: Exception) {
                        resolving = false
                        record("NsdManager self-check resolve threw ${error.javaClass.simpleName}")
                    }
                }
            }

            override fun onServiceLost(serviceInfo: NsdServiceInfo) = Unit

            override fun onDiscoveryStopped(serviceType: String) {
                synchronized(this@LinkDiscovery) {
                    if (generation == currentGeneration) record("NsdManager self-discovery stopped for $serviceType")
                }
            }

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                synchronized(this@LinkDiscovery) {
                    if (generation != currentGeneration) return
                    record("NsdManager self-discovery failed to start for $serviceType (code $errorCode)")
                    verification = LinkDiscoveryVerification.transition(
                        verification,
                        LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
                    )
                    beginFallback("self-discovery failed to start (code $errorCode)")
                }
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {
                synchronized(this@LinkDiscovery) {
                    if (generation == currentGeneration) record("NsdManager self-discovery stop failed for $serviceType (code $errorCode)")
                }
            }
        }
        discoveryListener = discovery
        try {
            nsdManager.discoverServices(TYPE, NsdManager.PROTOCOL_DNS_SD, discovery)
            record("Requested NsdManager self-discovery for $TYPE")
        } catch (error: Exception) {
            record("NsdManager self-discovery threw ${error.javaClass.simpleName}")
            verification = LinkDiscoveryVerification.transition(
                verification,
                LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
            )
            beginFallback("self-discovery threw ${error.javaClass.simpleName}")
        }
    }

    @Synchronized
    private fun beginFallback(reason: String) {
        if (verification == LinkDiscoveryVerification.State.VERIFIED ||
            (verification == LinkDiscoveryVerification.State.FALLBACK && fallbackPending) || responder.running
        ) return
        val currentGeneration = generation
        if (verification != LinkDiscoveryVerification.State.FALLBACK) {
            verification = LinkDiscoveryVerification.transition(
                verification,
                LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
            )
        }
        if (verification != LinkDiscoveryVerification.State.FALLBACK) return
        fallbackPending = true
        removeCallbacks(currentGeneration)
        stopSelfDiscovery(currentGeneration)
        Diagnostics.record("discovery", "CastBay Link self-check selected built-in mDNS fallback: $reason")
        record("Built-in responder fallback requested: $reason; NSD registered=$registered")

        val registration = registrationListener
        if (registration == null) {
            finishFallback(currentGeneration)
            return
        }
        postForGeneration(currentGeneration, UNREGISTER_TIMEOUT_MS) { finishFallback(currentGeneration) }
        try {
            nsdManager.unregisterService(registration)
        } catch (error: Exception) {
            Log.w(TAG, "Could not unregister $TYPE before fallback", error)
            record("NsdManager unregister before fallback threw ${error.javaClass.simpleName}")
            finishFallback(currentGeneration)
        }
    }

    @Synchronized
    private fun finishFallback(currentGeneration: Int) {
        if (generation != currentGeneration || !fallbackPending || verification != LinkDiscoveryVerification.State.FALLBACK) return
        removeCallbacks(currentGeneration)
        fallbackPending = false
        registered = false
        registrationListener = null
        val (host, service) = own ?: return
        val started = responder.start(host, listOf(service))
        record(if (started) "Built-in mDNS responder active for $TYPE" else "Built-in mDNS responder failed for $TYPE")
    }

    @Synchronized
    private fun stopSelfDiscovery(currentGeneration: Int) {
        if (generation != currentGeneration) return
        val discovery = discoveryListener ?: return
        discoveryListener = null
        try {
            nsdManager.stopServiceDiscovery(discovery)
        } catch (error: IllegalArgumentException) {
            Log.d(TAG, "Self-discovery was not active", error)
        } catch (error: Exception) {
            record("NsdManager self-discovery stop threw ${error.javaClass.simpleName}")
        }
    }

    private fun postForGeneration(currentGeneration: Int, delayMs: Long, action: () -> Unit) {
        mainHandler.postDelayed({
            synchronized(this) {
                if (generation == currentGeneration) action()
            }
        }, delayMs)
    }

    private fun removeCallbacks(currentGeneration: Int) {
        // Each timeout also checks its generation, so removing every callback is safe during stop/restart.
        mainHandler.removeCallbacksAndMessages(null)
    }

    @Synchronized
    fun stop() {
        generation++
        mainHandler.removeCallbacksAndMessages(null)
        stopSelfDiscovery(generation)
        responder.stop()
        own = null
        fallbackPending = false
        resolving = false
        registered = false
        verification = LinkDiscoveryVerification.State.REGISTERING
        expectedServiceName = null
        expectedPort = 0
        expectedReceiverId = ""
        val discovery = discoveryListener
        discoveryListener = null
        if (discovery != null) runCatching { nsdManager.stopServiceDiscovery(discovery) }
        val registration = registrationListener
        registrationListener = null
        if (registration != null) {
            try {
                nsdManager.unregisterService(registration)
            } catch (error: IllegalArgumentException) {
                Log.d(TAG, "$TYPE was not registered", error)
            }
        }
    }

    private fun record(message: String) {
        Log.i(TAG, message)
        Diagnostics.record("discovery", "CastBay Link: $message")
    }

    companion object {
        const val TYPE = "_castbay._tcp"
        private const val TAG = "CastBayLink"
        private const val REGISTRATION_TIMEOUT_MS = 8_000L
        private const val SELF_DISCOVERY_TIMEOUT_MS = 4_000L
        private const val UNREGISTER_TIMEOUT_MS = 1_000L

        /** What senders should expect: `open`, `ask` (allowed on the TV) or `pin` (a code to type). */
        fun pairMode(settings: ReceiverSettings) = when (settings.access) {
            ReceiverSettings.ACCESS_CONFIRM -> "ask"
            ReceiverSettings.ACCESS_PIN, ReceiverSettings.ACCESS_PASSWORD -> "pin"
            else -> "open"
        }
    }
}
