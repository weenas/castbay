package com.weenas.castbay.service.desktop

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LinkDiscoveryVerificationTest {
    private val expectedName = "CastBay Living Room"
    private val expectedType = "_castbay._tcp"
    private val receiverId = "a1b2c3d4e5f60718"

    @Test
    fun `registration remains provisional until self-discovery resolves`() {
        assertEquals(
            LinkDiscoveryVerification.State.VERIFYING,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.REGISTERING,
                LinkDiscoveryVerification.Event.REGISTRATION_SUCCEEDED
            )
        )
        assertEquals(
            LinkDiscoveryVerification.State.VERIFIED,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.VERIFYING,
                LinkDiscoveryVerification.Event.SELF_SERVICE_FOUND
            )
        )
    }

    @Test
    fun `registration failure and self-discovery timeout select fallback`() {
        assertEquals(
            LinkDiscoveryVerification.State.FALLBACK,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.REGISTERING,
                LinkDiscoveryVerification.Event.REGISTRATION_FAILED
            )
        )
        assertEquals(
            LinkDiscoveryVerification.State.FALLBACK,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.VERIFYING,
                LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
            )
        )
    }

    @Test
    fun `verified and fallback states ignore late callbacks`() {
        assertEquals(
            LinkDiscoveryVerification.State.VERIFIED,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.VERIFIED,
                LinkDiscoveryVerification.Event.SELF_DISCOVERY_FAILED
            )
        )
        assertEquals(
            LinkDiscoveryVerification.State.FALLBACK,
            LinkDiscoveryVerification.transition(
                LinkDiscoveryVerification.State.FALLBACK,
                LinkDiscoveryVerification.Event.SELF_SERVICE_FOUND
            )
        )
    }

    @Test
    fun `resolved service must match name type port and stable receiver id`() {
        assertTrue(resolved(type = "_CASTBAY._TCP."))
        assertFalse(resolved(name = "Another TV"))
        assertFalse(resolved(type = "_airplay._tcp"))
        assertFalse(resolved(port = 35672))
        assertFalse(resolved(id = "different-receiver"))
        assertFalse(resolved(id = null))
    }

    @Test
    fun `discovery candidates are filtered before resolution`() {
        assertTrue(LinkDiscoveryVerification.matchesCandidate(expectedName, expectedType, expectedName, "_castbay._tcp."))
        assertFalse(LinkDiscoveryVerification.matchesCandidate(expectedName, expectedType, "Other", expectedType))
        assertFalse(LinkDiscoveryVerification.matchesCandidate(expectedName, expectedType, expectedName, "_airplay._tcp"))
    }

    private fun resolved(
        name: String = expectedName,
        type: String = expectedType,
        port: Int = 35671,
        id: String? = receiverId
    ) = LinkDiscoveryVerification.matchesResolved(
        expectedName,
        expectedType,
        35671,
        receiverId,
        name,
        type,
        port,
        id?.let { mapOf("id" to it.toByteArray(Charsets.UTF_8)) } ?: emptyMap()
    )
}
