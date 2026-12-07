import test from "node:test";
import assert from "node:assert/strict";
import {
  stableReleaseVersion,
  compareVersionParts,
  selectLatestStableRelease,
  isAllowedUpdateAsset
} from "../src/index.js";

test("Android tags accept only stable semantic versions", () => {
  assert.equal(stableReleaseVersion("android", "v0.3.13").text, "0.3.13");
  assert.equal(stableReleaseVersion("android", "v0.3.13-rc.1"), null);
  assert.equal(stableReleaseVersion("android", "desktop-v0.3.13"), null);
});

test("Windows tags accept only stable desktop versions", () => {
  assert.equal(stableReleaseVersion("windows", "desktop-v0.1.6").text, "0.1.6");
  assert.equal(stableReleaseVersion("windows", "desktop-v0.1.6-beta.1"), null);
  assert.equal(stableReleaseVersion("windows", "v0.1.6"), null);
});

test("stable releases sort by numeric semantic version and ignore prereleases", () => {
  const releases = [
    { tag_name: "v0.9.9", draft: false, prerelease: false },
    { tag_name: "v0.10.0", draft: false, prerelease: true },
    { tag_name: "v0.10.0", draft: true, prerelease: false },
    { tag_name: "v0.3.13", draft: false, prerelease: false },
    { tag_name: "v0.3.12", draft: false, prerelease: false }
  ];
  const selected = selectLatestStableRelease("android", releases);
  assert.equal(selected.version.text, "0.9.9");
});

test("Windows stable release selection ignores Android tags", () => {
  const releases = [
    { tag_name: "v1.0.0", draft: false, prerelease: false },
    { tag_name: "desktop-v0.1.5", draft: false, prerelease: true },
    { tag_name: "desktop-v0.1.4", draft: false, prerelease: false }
  ];
  const selected = selectLatestStableRelease("windows", releases);
  assert.equal(selected.version.text, "0.1.4");
});

test("semantic version components are compared numerically", () => {
  assert.equal(compareVersionParts([0, 10, 0], [0, 9, 9]), 1);
  assert.equal(compareVersionParts([0, 3, 12], [0, 3, 13]), -1);
  assert.equal(compareVersionParts([0, 3, 13], [0, 3, 13]), 0);
});

test("asset proxy only exposes the expected app assets for a release", () => {
  assert.equal(isAllowedUpdateAsset("android", "0.3.13", "KirinBots-0.3.13-arm64-v8a.apk"), true);
  assert.equal(isAllowedUpdateAsset("android", "0.3.13", "KirinBots-0.3.12-arm64-v8a.apk"), false);
  assert.equal(isAllowedUpdateAsset("android", "0.3.13", "private.env"), false);
  assert.equal(isAllowedUpdateAsset("windows", "0.1.6", "Kirin-Bots-Desktop-Setup.exe"), true);
  assert.equal(isAllowedUpdateAsset("windows", "0.1.6", "bot.log"), false);
});
