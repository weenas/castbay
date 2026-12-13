package com.weenas.castbay.service.desktop

import java.util.Locale

/** Small, deterministic checks for deciding whether NsdManager can actually find CastBay Link. */
internal object LinkDiscoveryVerification {
    enum class State { REGISTERING, VERIFYING, VERIFIED, FALLBACK }
    enum class Event { REGISTRATION_SUCCEEDED, REGISTRATION_FAILED, SELF_SERVICE_FOUND, SELF_DISCOVERY_FAILED }

    fun transition(state: State, event: Event): State {
        if (state == State.VERIFIED || state == State.FALLBACK) return state
        return when (event) {
            Event.REGISTRATION_SUCCEEDED -> State.VERIFYING
            Event.SELF_SERVICE_FOUND -> if (state == State.VERIFYING) State.VERIFIED else state
            Event.REGISTRATION_FAILED, Event.SELF_DISCOVERY_FAILED -> State.FALLBACK
        }
    }

    fun matchesCandidate(
        expectedName: String?,
        expectedType: String,
        serviceName: String,
        serviceType: String
    ): Boolean = expectedName.equals(serviceName, ignoreCase = true) && sameType(expectedType, serviceType)

    fun matchesResolved(
        expectedName: String?,
        expectedType: String,
        expectedPort: Int,
        expectedReceiverId: String,
        serviceName: String,
        serviceType: String,
        port: Int,
        attributes: Map<String, ByteArray>
    ): Boolean {
        if (!matchesCandidate(expectedName, expectedType, serviceName, serviceType) || port != expectedPort) return false
        val resolvedId = attributes.entries.firstOrNull { it.key.equals("id", ignoreCase = true) }
            ?.value?.toString(Charsets.UTF_8)
        return resolvedId == expectedReceiverId
    }

    private fun sameType(first: String, second: String): Boolean =
        first.trimEnd('.').lowercase(Locale.ROOT) == second.trimEnd('.').lowercase(Locale.ROOT)
}
