# SecDogie Life — iOS TestFlight 云端一键发版指南

本仓库已包含完整的 iOS 17+ App 工程定义（`ios/project.yml` + `ios/SecDogieLifeApp/`）、链接现有 `ios/SecDogieLife` Swift Package 的 30B 海马体锚点与 4 级后台生命调度器、1024×1024 无透明底海洋珊瑚 `AppIcon`、隐私清单 `PrivacyInfo.xcprivacy`，以及自动化工作流 [`.github/workflows/ios-testflight.yml`](../.github/workflows/ios-testflight.yml)。

你**无需在本地打开 Xcode 手动打包**——只需在 GitHub 仓库的 **Settings → Secrets and variables → Actions → Repository secrets** 中填入以下 **5 个 Secrets**，推送 `ios-v*` 标签即可全自动签名并上传至 App Store Connect TestFlight。

---

## 只需填写的 5 个 GitHub Secrets

| # | Secret 名称 | 获取位置 | 填写格式 |
|---|---|---|---|
| 1 | `ASC_KEY_ID` | App Store Connect → 用户和访问 → 集成 → **App Store Connect API** → 新建密钥（权限选 `App Manager`） | 10 位 Key ID（例如 `2X9R4HXF34`） |
| 2 | `ASC_ISSUER_ID` | 同页面顶部 **Issuer ID** | UUID 字符串（例如 `69a6de70-xxxx-xxxx-xxxx-xxxxxxxxxxxx`） |
| 3 | `ASC_KEY_P8` | 下载的 `AuthKey_<KEY_ID>.p8` 文件（仅能下载一次，请妥善备份） | 原文（含 `-----BEGIN PRIVATE KEY-----`）或 Base64 单行均可，工作流自动识别 |
| 4 | `IOS_DIST_CERT_P12` | Apple Developer → Certificates 创建 **Apple Distribution** 证书，导出 `.p12`（若导出时未设密码可不填下方可选变量） | Base64 单行：`base64 -i dist.p12 \| tr -d '\n'` |
| 5 | `IOS_PROVISIONING_PROFILE` | Apple Developer → Profiles 为 `com.secdogie.life` 创建 **App Store Connect** 分发描述文件（`.mobileprovision`） | Base64 单行：`base64 -i profile.mobileprovision \| tr -d '\n'` |

> **可选补充项（按需配置）**：
> - `IOS_DIST_CERT_PASSWORD`（Secret）：如果你的 `.p12` 导出时设置了密码，填在这里；无密码留空即可。
> - `IOS_BUNDLE_ID`（Repository **Variable**，非 Secret）：默认 Bundle ID 为 `com.secdogie.life`。如果你在 Apple Developer 注册了自定义 Bundle ID，可直接通过此 Variable（或手动触发 `workflow_dispatch` 的 `bundle_id` 参数）覆盖。

---

## 一键触发 TestFlight 发版

### 方式 A：推送 `ios-v*` 版本标签（推荐）

```bash
git tag ios-v1.3.0
git push origin ios-v1.3.0
```

工作流会自动：
1. 在 `macos-latest` 校验 `AppIcon-1024.png` 为精确 `1024×1024` 无 Alpha 通道 PNG；
2. 运行 `ios/SecDogieLife` SwiftPM 单元测试并通过 `xcodegen` 生成 `SecDogieLifeApp.xcodeproj`；
3. 先验证 `iOS Simulator` 零报错编译；
4. 在临时 Keychain 中导入 `.p12` 与 `.mobileprovision`，从标签提取版本号 `1.3.0`（Build 号取 `github.run_number`），执行 `xcodebuild archive` 与 `exportArchive`；
5. 调用 `xcrun altool --upload-app` 上传 `.ipa` 至 App Store Connect TestFlight；
6. 在 `if: always()` 清理阶段彻底删除临时 Keychain、`.p8` 私钥与描述文件。

### 方式 B：GitHub Actions 页面手动触发

打开 **Actions → `ios-testflight` → Run workflow**，勾选 `upload_testflight: true`（可选修改 `bundle_id`）即可。

---

## 本地 macOS 预览与重新生成图标（可选）

```bash
# 1. 如更新了 site/assets/coral-icon.svg，重新生成 1024x1024 无透明底 AppIcon
python3 ios/scripts/generate_appicon.py

# 2. 生成 Xcode 工程并打开
brew install xcodegen
xcodegen generate --spec ios/project.yml
open ios/SecDogieLifeApp.xcodeproj

# 3. 命令行无签名编译验证
xcodebuild build \
  -project ios/SecDogieLifeApp.xcodeproj \
  -scheme SecDogieLifeApp \
  -configuration Debug \
  -destination 'generic/platform=iOS Simulator' \
  CODE_SIGNING_ALLOWED=NO
```
