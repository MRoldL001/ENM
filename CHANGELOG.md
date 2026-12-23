# ENM 更新日志

## 0.4.2

- vibe coding 了镜像源切换功能后发现被过度设计了，审查机制过于严格，现在它被修改成了直接替换 `https://github.com` 为配置的镜像地址

  - 以及移除了 enm-project.json 与 `enm sdk installed --json`  中的 sha256 信息

- 移除了骸音シーエ

## 0.4.1

- 修复了安装器偶现 403 限流导致无法获取 GitHub Release 安装源的问题
- 移除了骸音シーエ

## 0.4.0

- `enm sdk install --project .` 现在按项目锁定版本安装 SDK，已有安装可直接复用
- `enm-project.json` 支持可选的 `eui.requires`。可声明窗口后端、渲染后端、Markdown 和模块要求，由 `doctor` 和构建流程核对 SDK 导出的配置
- GitHub Actions 生成器支持 `--platform`，可选择 Windows、Linux、macOS 或三平台矩阵。工作流从当前提交读取 SDK 版本，安装 Linux 依赖，并分平台上传应用包和校验文件
- 项目许可证由 MIT 变更为 [MITNC-1.0](LICENSE)，同步更新 Python 包元数据和 `enm about`，第三方许可证保持不变
- 新项目的默认测试会检查标题、页面 ID 和窗口尺寸是否有效，允许修改初始值，CTest 未发现测试时则返回失败
- 部署包现在包含应用版本、上游 SDK 随附的许可证和带版本号的共享库
- 修复自定义 `build_dir` 下找不到程序，以及 `package` 删除已有部署目录的问题
- SDK 安装现在会在遇到临时权限错误时重试，覆盖安装失败时恢复原 SDK
- 修复 `configure --force` 回退后仍向 CMake 传入原锁定版本的问题。目标、项目版本或 SDK 版本与构建缓存不一致时会提示重新配置
- 修复应用名与 CMake 保留目标或模板文本冲突、标题含引号时生成错误代码的问题
- enm-project.json 更新到版本 3，新增配置项如下：
  - 新增 `eui.source`，支持自定义 EUI-NEO SDK 安装源。
  - 新增 `eui.sha256`，支持按平台锁定 SDK 摘要，允许不依赖 GitHub API 下载，同时校验已有安装记录。
- `enm sdk install` 新增 `--source`，允许临时更换安装源
- `enm init` 新增 `--sdk-source`，允许创建项目时指定安装源
- `enm sdk installed --json` 新增平台、安装源及 SHA-256 信息
- `enm doctor fix` 和 GitHub Actions 支持使用项目指定的 SDK 安装源
- 增强项目配置合法性检查，可提前发现无效版本、编译器约束及构建目录等问题
- `enm ci init github` 默认不再覆盖已有工作流，可通过 `--force` 覆盖
- 修复 `enm init --version latest` 未解析为实际版本号的问题
- 修复 GitHub API 请求失败时错误提示版本不存在的问题
- 现在会根据项目、SDK 和生成器要求动态检查 CMake 最低版本，CTest 最低版本为 3.20，从 v0.5.9 起将不再检查 Xmake
- 统一了 `doctor`、`--deep` 和 `configure` 的编译器选择逻辑
- 修复其他编译器可用导致实际选中编译器版本不达标却通过检查的问题
- 修复 Windows 下 Visual Studio 版本与生成器不匹配的问题
- SDL2、Vulkan 现在改为了实际编译链接验证
- 增强 SDK 完整性检查，覆盖导出目标、入口源码、依赖库及跨平台动态库
- 修复注释、无关 CMake 文件及大小写导致的后端误判
- 修复 `doctor fix` 参数丢失、CMake 与 CTest 重复安装、Windows 安装后 PATH 未刷新问题
- 修复 `doctor fix --json` 输出及非交互模式问题
- Windows 安装器改用独立 Python 虚拟环境，减少对系统 Python 环境的影响
- 支持识别旧版安装并迁移
- 增加启动器验证、安装失败回滚和降级保护
- 增强卸载安全检查，避免误删非 ENM 管理的文件
- 改进了 GitHub 请求限流及下载失败提示
- 现在 GitHub Actions 将会默认生成当前系统对应的工作流。
- 部署目录增加了额外的路径安全检查，防止覆盖输入程序及项目外目录
- 如果你是想为 ENM 贡献代码的开发者，现在重复的测试被合并了，并补充了安装回滚、配置校验、缓存失效和打包回归测试，单元测试数量缩减到了 92 项
- 移除了骸音シーエ和 Anthropic，**F\*\*K ANTHROPIC**

## 0.3.0

- 现在 `enm doctor` 默认不再主动检查网络，仅在 EUI_DEPS_MODE=fetch 或旧版 SDK 需要拉取源码时才出现 network 检查
- 安装新 eui-sdk 时，将不会切换激活的 sdk 版本，除非当前没有任何 sdk 被激活
- 在使用 `enm doctor` 检查 compiler 时，会分别列出 `msvc` `gcc` `clang` 三个编译器的状态
- 在 doctor fix 完成后，在重跑确认后使用 ++ 来展示修复项
- `enm doctor fix` 现在支持自动安装项目指定的 EUI-NEO SDK 版本
- 加入一个新命令 `enm lock-compiler` 用于锁定项目的编译器版本
  - 对于 `configure build` 等操作，可以使用 `--force` 参数强制忽略锁定版本
- enm-project.json 更新到版本2，加入新的配置项 "toolchain"，对于旧版配置文件保留兼容
- 现在 `--deep` 会在保留 configure 检查的基础上额外做 build + link 检查
- 现在为doctor 添加 `--project` 参数时：
  - ENM 会忽略项目不需要的配置
  - ENM 会检查编译器约束并反馈
  - `--deep` 参数会调用该项目实际使用工具链来检查
- 修复依赖安装过程缺少 spinner 动画的问题
- 修复 `enm doctor fix --project` 对 toolchain 要求的错误提示
- 如果你是开发者，ENM 现在的单元测试数量扩展到了110个
- 移除了骸音シーエ

## 0.2.3

- 加入了 `about` 命令，可以查看ENM 的版本号、维护者与许可证信息
- 更改了 deep probe 成功消息的措辞
- 更改了一些文本的颜色，增强可读性
- 修复了安装器的一系列 bug
- 移除了骸音シーエ

## 0.2.2

- 修复了 `enm doctor` 命令 在 fix 模式下 winget 回传输出的中文编码问题
- 移除了骸音シーエ

## 0.2.1

- 修复了 `enm doctor` 命令中与其 fix 模式中 `--project` 参数的一系列问题
- 移除了骸音シーエ

## 0.2.0

- `enm doctor` 现在会做真实环境探测，而不是简单匹配版本号
- 可以使用 `enm doctor fix` 一键修复环境
- 为 `enm doctor` 及 fix 模式加入 `--project` 参数，支持推断指定项目目录依赖
- 如果你是开发者，ENM 现在的单元测试数量扩展到了50+个
- 移除了骸音シーエ

## 0.1.0

- 首次构建应用
