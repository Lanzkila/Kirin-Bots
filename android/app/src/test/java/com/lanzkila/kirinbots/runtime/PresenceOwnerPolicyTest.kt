package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PresenceOwnerPolicyTest {
    @Test
    fun readsSingleApplicationOwner() {
        val owners = PresenceOwnerPolicy.ownerIds(
            """{"owner":{"id":"12345678901234567","username":"owner"}}"""
        )
        assertEquals(setOf("12345678901234567"), owners)
    }

    @Test
    fun readsApplicationTeamMembersAndOwner() {
        val owners = PresenceOwnerPolicy.ownerIds(
            """{
                "owner": null,
                "team": {
                    "owner_user_id": "12345678901234567",
                    "members": [
                        {"user":{"id":"12345678901234567"}},
                        {"user":{"id":"23456789012345678"}},
                        {"id":"invalid"}
                    ]
                }
            }"""
        )
        assertEquals(setOf("12345678901234567", "23456789012345678"), owners)
    }

    @Test
    fun ignoresMalformedAndMissingOwners() {
        assertTrue(PresenceOwnerPolicy.ownerIds("""{"owner":null,"team":null}""").isEmpty())
        assertTrue(PresenceOwnerPolicy.ownerIds("""{"owner":{"id":"not-a-snowflake"}}""").isEmpty())
    }
}
