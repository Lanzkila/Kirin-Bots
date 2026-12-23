import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def read_android(path):
    return (ROOT / path).read_text(encoding="utf-8")


def parse_android_xml(path):
    return ET.fromstring(read_android(path))


def resource_value(path, resource_name):
    root = parse_android_xml(path)
    element = root.find(f"./color[@name='{resource_name}']")
    if element is None or not element.text:
        raise AssertionError(f"Missing color resource {resource_name!r} in {path}")
    return element.text.strip()


class AndroidSplashSourceTests(unittest.TestCase):
    def test_splash_background_matches_light_and_dark_compose_palettes(self):
        self.assertEqual(
            "#F8F7FC",
            resource_value(
                "android/app/src/main/res/values/kirinbots_icon_colors.xml",
                "kirinbots_splash_background",
            ),
        )
        self.assertEqual(
            "#101116",
            resource_value(
                "android/app/src/main/res/values-night/kirinbots_icon_colors.xml",
                "kirinbots_splash_background",
            ),
        )

        # The adaptive launcher icon keeps its existing background; only the splash changes.
        self.assertEqual(
            "#0B1028",
            resource_value(
                "android/app/src/main/res/values/kirinbots_icon_colors.xml",
                "kirinbots_icon_background",
            ),
        )

    def test_legacy_window_and_status_bar_share_the_splash_resource(self):
        styles = parse_android_xml("android/app/src/main/res/values/styles.xml")
        theme = styles.find("./style[@name='KirinBots.Theme']")
        self.assertIsNotNone(theme)

        values = {
            item.get("name"): (item.text or "").strip()
            for item in theme.findall("./item")
        }
        self.assertEqual("@color/kirinbots_splash_background", values.get("android:statusBarColor"))
        self.assertEqual("@drawable/kirinbots_splash_background", values.get("android:windowBackground"))

        drawable = parse_android_xml(
            "android/app/src/main/res/drawable/kirinbots_splash_background.xml"
        )
        solid = drawable.find("./solid")
        self.assertIsNotNone(solid)
        self.assertEqual("@color/kirinbots_splash_background", solid.get(ANDROID_NS + "color"))

    def test_android_12_system_splash_uses_shared_background_without_a_second_logo(self):
        styles = parse_android_xml("android/app/src/main/res/values-v31/styles.xml")
        splash = styles.find("./style[@name='KirinBots.SplashTheme']")
        self.assertIsNotNone(splash)

        values = {
            item.get("name"): (item.text or "").strip()
            for item in splash.findall("./item")
        }
        self.assertEqual("@color/kirinbots_splash_background", values.get("android:windowSplashScreenBackground"))
        self.assertEqual("@drawable/kirinbots_splash_empty", values.get("android:windowSplashScreenAnimatedIcon"))
        self.assertEqual("@android:color/transparent", values.get("android:windowSplashScreenIconBackgroundColor"))
        self.assertEqual("0", values.get("android:windowSplashScreenAnimationDuration"))

    def test_compose_splash_is_commented_out_and_dashboard_launches_directly(self):
        activity = read_android(
            "android/app/src/main/java/com/lanzkila/kirinbots/MainActivity.kt"
        )
        active_lines = [
            line for line in activity.splitlines()
            if not line.lstrip().startswith("//")
        ]
        active_source = "\\n".join(active_lines)

        self.assertIn("enableEdgeToEdge()", active_source)
        self.assertIn("applyStartupWindowBackground(manager.themeMode)", active_source)
        self.assertIn("KirinBotsTheme(themeMode = manager.themeMode)", active_source)
        self.assertIn("BotManagerScreen(manager)", active_source)
        self.assertNotIn("KirinSplashScreen(", active_source)
        self.assertNotIn("rememberSaveable", active_source)
        self.assertNotIn("mutableStateOf", active_source)

        # Keep the original splash imports and launch branch in // comments for easy restoration.
        self.assertIn("// import com.lanzkila.kirinbots.ui.KirinSplashScreen", activity)
        self.assertIn("// var showSplash by rememberSaveable", activity)
        self.assertIn("//         KirinSplashScreen(onFinished = { showSplash = false })", activity)
        self.assertIn("fun KirinSplashScreen(onFinished: () -> Unit)", read_android(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/KirinSplashScreen.kt"
        ))

        theme = read_android(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/theme/Theme.kt"
        )
        self.assertIn("window.statusBarColor = android.graphics.Color.TRANSPARENT", theme)
        self.assertIn("isAppearanceLightStatusBars = !useDarkTheme", theme)
        self.assertIn("isAppearanceLightNavigationBars = !useDarkTheme", theme)

    def test_full_mascot_and_platform_intro_is_preserved(self):
        splash = read_android(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/KirinSplashScreen.kt"
        )
        required_content = (
            "R.drawable.kirinbots_brand",
            "DISCORD BOT MANAGER",
            'PlatformLabel(R.drawable.platform_android, "Android")',
            'PlatformLabel(R.drawable.platform_desktop, "Desktop")',
            'PlatformLabel(R.drawable.platform_nodejs, "Node.js")',
            'PlatformLabel(R.drawable.platform_python, "Python")',
            "Manage your bots in one place",
            "Kirin Bots • ",
        )
        for value in required_content:
            with self.subTest(value=value):
                self.assertIn(value, splash)

        self.assertNotIn("#0B1028", splash)
        self.assertIn("delay(1150)", splash)
        self.assertNotIn("delay(1750)", splash)


if __name__ == "__main__":
    unittest.main()
