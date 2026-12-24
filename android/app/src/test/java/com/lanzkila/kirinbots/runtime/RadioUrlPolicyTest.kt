package com.lanzkila.kirinbots.runtime

import java.net.InetAddress
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class RadioUrlPolicyTest {
    private fun address(vararg octets: Int): InetAddress =
        InetAddress.getByAddress(octets.map(Int::toByte).toByteArray())

    @Test
    fun allowsHttpAndHttpsOnlyWhenAllResolvedAddressesArePublic() {
        val publicAddress = address(1, 1, 1, 1)
        assertEquals(
            "https://radio.example.com/live",
            RadioUrlPolicy.validateResolved("https://radio.example.com/live", listOf(publicAddress))
        )
        assertEquals(
            "http://radio.example.com:8080/stream",
            RadioUrlPolicy.validateResolved("http://radio.example.com:8080/stream", listOf(publicAddress))
        )
    }

    @Test
    fun rejectsLocalSchemesCredentialsFragmentsAndReservedHosts() {
        listOf(
            "file:///etc/passwd",
            "https://user:pass@radio.example.com/live",
            "https://radio.example.com/live#secret",
            "https://localhost/live",
            "https://printer.local/live",
            "https://radio.example.test/live"
        ).forEach { input ->
            assertThrows(IllegalArgumentException::class.java) {
                RadioUrlPolicy.validateResolved(input, listOf(address(1, 1, 1, 1)))
            }
        }
    }

    @Test
    fun rejectsPrivateReservedAndMixedDnsResults() {
        val rejected = listOf(
            address(10, 0, 0, 1),
            address(127, 0, 0, 1),
            address(192, 168, 1, 1),
            address(169, 254, 1, 1),
            address(100, 64, 0, 1),
            address(224, 0, 0, 1)
        )
        rejected.forEach { ip ->
            assertFalse(RadioUrlPolicy.isPublicAddress(ip))
            assertThrows(IllegalArgumentException::class.java) {
                RadioUrlPolicy.validateResolved("https://radio.example.com/live", listOf(ip))
            }
        }
        assertThrows(IllegalArgumentException::class.java) {
            RadioUrlPolicy.validateResolved(
                "https://radio.example.com/live",
                listOf(address(1, 1, 1, 1), address(192, 168, 1, 1))
            )
        }
    }

    @Test
    fun rejectsInvalidHostsAndUrlsWithoutDnsResults() {
        listOf(
            "https:///missing-host",
            "https://singlelabel/live",
            "https://radio.example.com:" + (65536) + "/live",
            "https://radio.example.com/" + "a".repeat(2050)
        ).forEach { input ->
            assertThrows(IllegalArgumentException::class.java) {
                RadioUrlPolicy.validateResolved(input, listOf(address(1, 1, 1, 1)))
            }
        }
        assertThrows(IllegalArgumentException::class.java) {
            RadioUrlPolicy.validateResolved("https://radio.example.com/live", emptyList())
        }
    }

    @Test
    fun rejectsIpv6LoopbackAndUlaButAllowsGlobalUnicast() {
        val loopback = InetAddress.getByName("::1")
        val ula = InetAddress.getByName("fd00::1")
        val global = InetAddress.getByName("2606:4700:4700::1111")
        assertFalse(RadioUrlPolicy.isPublicAddress(loopback))
        assertFalse(RadioUrlPolicy.isPublicAddress(ula))
        assertTrue(RadioUrlPolicy.isPublicAddress(global))
    }
}
