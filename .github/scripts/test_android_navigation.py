import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read_source(path):
    return (ROOT / path).read_text(encoding="utf-8")


class AndroidRememberLastPageContractTests(unittest.TestCase):
    def test_last_page_store_is_private_and_validates_restored_values(self):
        source = read_source(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/RememberLastPage.kt"
        )
        self.assertIn("getSharedPreferences", source)
        self.assertIn("RememberLastPagePolicy.restore", source)
        self.assertIn("it.isNotBlank() && it in allowedValues", source)
        self.assertIn("KEY_CURRENT_PAGE", source)
        self.assertIn("KEY_SETTINGS_DESTINATION", source)

    def test_current_page_and_settings_subpage_are_restored_without_a_settings_toggle(self):
        screen = read_source(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt"
        )
        self.assertIn("RememberLastPage(context.applicationContext)", screen)
        self.assertIn("RememberLastPage.KEY_CURRENT_PAGE", screen)
        self.assertIn("RememberLastPage.KEY_PAGE_BEFORE_SETTINGS", screen)
        self.assertIn("RememberLastPage.KEY_PAGE_BEFORE_PRESENCE", screen)
        self.assertIn("RememberLastPage.KEY_SETTINGS_DESTINATION", screen)
        self.assertIn("RememberLastPage.KEY_SETTINGS_PARENT", screen)
        self.assertIn("RememberLastPage.KEY_ENGINE_UPDATES_SECTION", screen)
        self.assertIn("rememberSaveable", screen)
        self.assertNotIn("Remember Last Page", screen)
        self.assertNotIn("Auto Focus", screen)

        additional_settings = read_source(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt"
        )
        self.assertNotIn("remember_last_page", additional_settings.lower())
        self.assertNotIn("auto_focus", additional_settings.lower())

    def test_engine_updates_remembers_its_last_open_section_without_autofocus(self):
        screen = read_source(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt"
        )
        start = screen.index("private fun EngineUpdatesPage(")
        end = screen.find("\nprivate fun ", start + 1)
        engine_updates = screen[start:end if end >= 0 else None]
        self.assertIn("RememberLastPage.KEY_ENGINE_UPDATES_SECTION", engine_updates)
        self.assertIn("lastPageStore.save(", engine_updates)
        self.assertNotIn("sectionOffsets", engine_updates)
        self.assertNotIn("LaunchedEffect(expandedSection)", engine_updates)

        additional_settings = read_source(
            "android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt"
        )
        self.assertNotIn("Remember Last Page", additional_settings)


if __name__ == "__main__":
    unittest.main()
