package com.lanzkila.kirinbots.runtime

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

class YouTubeThumbnailPolicyTest {
    @Test
    fun selectsLargestTrustedThumbnailFromMetadata() {
        val metadata = JSONObject().put(
            "thumbnails",
            JSONArray()
                .put(JSONObject().put("url", "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg").put("width", 480).put("height", 360))
                .put(JSONObject().put("url", "https://img.youtube.com/vi/abcdefghijk/maxresdefault.jpg").put("width", 1280).put("height", 720))
        )
        assertEquals(
            "https://img.youtube.com/vi/abcdefghijk/maxresdefault.jpg",
            YouTubeThumbnailPolicy.select(metadata, "abcdefghijk")
        )
    }

    @Test
    fun rejectsUntrustedHostsCredentialsAndPorts() {
        val metadata = JSONObject().put(
            "thumbnails",
            JSONArray()
                .put(JSONObject().put("url", "https://youtube.com.evil.test/maxresdefault.jpg").put("width", 2000).put("height", 2000))
                .put(JSONObject().put("url", "https://user:pass@i.ytimg.com/vi/abcdefghijk/hqdefault.jpg"))
                .put(JSONObject().put("url", "https://i.ytimg.com:443/vi/abcdefghijk/hqdefault.jpg"))
        )
        assertEquals(
            "https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg",
            YouTubeThumbnailPolicy.select(metadata, "abcdefghijk")
        )
    }

    @Test
    fun usesDimensionsWhenUrlDoesNotExposePresetQuality() {
        val metadata = JSONObject().put(
            "thumbnails",
            JSONArray()
                .put(JSONObject().put("url", "https://i.ytimg.com/custom-low.jpg").put("width", 320).put("height", 180))
                .put(JSONObject().put("url", "https://i.ytimg.com/custom-high.jpg").put("width", 960).put("height", 540))
        )
        assertEquals(
            "https://i.ytimg.com/custom-high.jpg",
            YouTubeThumbnailPolicy.select(metadata, "abcdefghijk")
        )
    }

    @Test
    fun fallsBackToCanonicalMaxResolutionThumbnail() {
        assertEquals(
            "https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg",
            YouTubeThumbnailPolicy.select(JSONObject(), "abcdefghijk")
        )
    }
}
