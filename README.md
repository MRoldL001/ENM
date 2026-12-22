<div align="center">
  <img src="enm.png" alt="ENM Logo" width="325">
</div>

<br/>

<div align="center">
  <strong>ENM - 更轻松地安装 EUI-NEO SDK、检查环境、创建应用并打包</strong>
</div>

<br/>

<div align="center">
  <a href="https://github.com/sudoevolve/EUI-NEO"><img src="https://img.shields.io/badge/EUI--NEO-Repo-4867da?style=for-the-badge" alt="EUI-NEO Repo"></a>
  <a href="https://sudoevolve.github.io/EUI-NEO/"><img src="https://img.shields.io/badge/EUI--NEO-Website-4867da?style=for-the-badge" alt="EUI-NEO Website"></a>
</div>

<div align="center">
  <img src="https://img.shields.io/badge/ENM-0.4.0-2F80ED?style=flat-square" alt="ENM 0.4.0">
  <img src="https://img.shields.io/badge/Python-%E2%89%A53.9-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/License-MITNC--1.0-red.svg?style=flat-square" alt="MIT License">
</div>

---

ENM 是一个非官方的 EUI-NEO 命令行工具。它帮你完成 SDK 下载、环境检查、应用创建、构建和打包，不需要把自己的应用放进 EUI-NEO 源码目录。

> [!IMPORTANT]
> ENM 会直接读取 EUI-NEO 的 [GitHub Releases](https://github.com/sudoevolve/EUI-NEO/releases)。版本列表、最新版和下载地址都来自上游，不需要等待 ENM 更新版本表。

## ✨ 能做什么

- 查看可用的 EUI-NEO 版本
- 下载并切换不同版本的 SDK
- 检查电脑是否具备构建条件并一键修复
- 一条命令创建新的 EUI-NEO 应用
- 配置、构建和简单测试应用
- 整理运行文件并生成 ZIP 或 tar.gz
- 按需创建 GitHub Actions

## 🚀 快速开始

### 准备环境

需要提前安装：

- Python 3.9 或更高版本
- 需要 C++17 编译器。CMake 基线为 3.14，使用 Visual Studio 2022 生成器时至少需要 3.21。运行测试需要 [CTest 3.20+](https://cmake.org/cmake/help/v3.20/release/3.20.html)。Windows 推荐安装 Visual Studio 2022 Build Tools 的 C++ 桌面开发工作负载。

### 安装 ENM

Windows 安装器会通过 `py -3` 或 `python` 查找带有 `venv` 的 Python 3.9+，并将 ENM 安装到 `%LOCALAPPDATA%\Programs\enm` 下的独立虚拟环境。请保留创建该环境的 Python。安装器不依赖 pip，本地源码安装无需联网。

#### 方式一：下载完整源码

适合需要离线保存源码、查看实现或之后重新安装的用户。

1. 打开 [ENM Releases](https://github.com/MRoldL001/ENM/releases)，选择需要的版本。
2. 展开 `Assets`，下载 GitHub 自动生成的 `Source code (zip)`。
3. 完整解压 ZIP。
4. 进入解压后的目录，双击 `install.cmd`。
5. 选择 `Install ENM from this folder`。

安装器会确认当前目录包含 `pyproject.toml` 和 `src/enm` 等必要文件，然后从本地源码安装。安装完成后，下载和解压的源码都不会被删除。

#### 方式二：只下载安装器

适合只想安装和使用 ENM、不想长期保存完整源码的用户。

1. 下载 [`install.cmd`](https://raw.githubusercontent.com/MRoldL001/ENM/main/install.cmd)。
2. 下载 [`install.ps1`](https://raw.githubusercontent.com/MRoldL001/ENM/main/install.ps1)。
3. 保持文件名不变，并把两个文件放进同一个文件夹。
4. 双击 `install.cmd`。
5. 选择 `Download ENM from GitHub Releases`，再用方向键选择版本并按 Enter。

两个安装器文件必须同时存在，因为 `install.cmd` 会启动同目录下的 `install.ps1`。联网安装会下载所选 Release 的 `Source code (zip)`，在系统临时目录中解压并安装；无论成功还是失败，临时下载和解压文件都会被清理。你手动下载的 `install.cmd` 和 `install.ps1` 不会被删除。

#### 从 PowerShell 启动

无论采用哪种下载方式，也可以在安装器所在目录打开 PowerShell：

```powershell
.\install.ps1
```

安装界面的两个选项分别表示：

- `Install ENM from this folder`：检查安装器所在目录是否包含完整 ENM 源码，然后从本地安装；不会删除本地源码。
- `Download ENM from GitHub Releases`：读取 [ENM Releases](https://github.com/MRoldL001/ENM/releases)，继续使用方向键选择版本，再下载该 Release 自动生成的 `Source code (zip)`。源码会被临时解压，并在安装结束后删除。

也可以跳过交互选择。以下命令任选一条。给 `install.cmd` 传入参数时，运行结束后不会暂停。

```powershell
.\install.cmd -Source Local
.\install.cmd -Source GitHub -Version 0.3.0
```

完成后请打开一个新终端并确认：

```powershell
enm --version
enm doctor
```

安装器拒绝降级，允许同版本重装。升级时会先在新环境核对版本，再切换启动器；切换后的验证失败会恢复旧启动器。旧版安装器通过 pip 安装的包会保留在原 Python 中。若终端仍显示旧版本，请用 `where.exe enm` 检查命令路径。

> [!WARNING]
> 只有完整解压 Release 源码后才能选择本地安装。只下载两个安装器文件时必须选择 GitHub Releases，并保持网络可用。

卸载时使用与安装器配套的 [uninstall.ps1](uninstall.ps1)。只下载了两个安装文件时，需另行下载该脚本。

```powershell
.\uninstall.ps1
```

卸载会移除安装器管理的虚拟环境、启动器和用户 PATH 项，保留 EUI-NEO SDK、缓存和项目。对于仍使用旧启动器的安装，卸载脚本只使用启动器记录的 Python 调用 pip。若该解释器不在 PATH 或 pip 失败，会保留启动器及 PATH 项。

也可以直接从源码安装：

```powershell
python -m pip install -e .
```

## 📦 安装 EUI-NEO SDK

先查看版本：

```powershell
enm sdk list
```

只查看某个版本：

```powershell
enm sdk list v0.6.7
```

示例输出：

```text
VERSION            PUBLISHED    HOST SDK INSTALLED ACTIVE
v0.5.6             2026-08-10   yes      yes       *
v0.5.5             2026-08-02   yes      no
```

- `HOST SDK`：该版本是否提供适合当前电脑的 SDK
- `INSTALLED`：是否已经安装到本机
- `ACTIVE`：星号表示当前使用的版本

只查看本机已经安装的 SDK（不访问网络）：

```powershell
enm sdk installed
```

示例输出：

```text
VERSION            ACTIVE  PATH
v0.5.6             *       C:\Users\name\AppData\Local\enm\sdks\v0.5.6\windows-x64
v0.5.5                     C:\Users\name\AppData\Local\enm\sdks\v0.5.5\windows-x64
```

安装最新版：

```powershell
enm sdk install latest
```

安装或切换指定版本：

```powershell
enm sdk install v0.5.5
enm sdk use v0.5.5
```

查看当前 SDK 的位置：

```powershell
enm sdk path
```

删除不再需要的版本时，必须明确写出版本号：

```powershell
enm sdk uninstall v0.5.5
```

命令不接受空版本。当前激活的 SDK 默认不能删除；请先用 `enm sdk use` 切换，或在确认后添加 `--force`。强制删除当前版本后将不再有激活版本。

下载完成后，ENM 会核对文件摘要。不同版本可以同时保留，切换版本不会覆盖其他 SDK。

### 更换 SDK 安装源

默认从 GitHub Releases 下载。可临时指定 HTTPS 镜像，或在创建项目时把镜像地址写入 `enm-project.json`。将下面的示例域名替换成实际镜像地址。

```powershell
# 仅本次安装使用镜像
enm sdk install v0.6.7 --source https://mirror.example/eui

# 将安装源保存到新项目，之后按项目安装
enm init demo --version v0.6.7 --sdk-source https://mirror.example/eui
enm sdk install --project demo

# 忽略项目镜像，从官方源重新下载，不改项目文件
enm sdk install --project demo --source github --force
```

镜像按 `<源地址>/<版本标签>/<官方文件名>` 提供原始压缩包，例如 `https://mirror.example/eui/v0.6.7/EUI-NEO-v0.6.7-windows-x64-sdk.zip`。地址不能包含账号、密码、查询参数或片段。

`--source` 优先于项目的 `eui.source`。只改源不会替换已安装的同版本 SDK，重新下载需加 `--force`。项目的 `doctor fix --project` 和生成的 GitHub Actions 也按清单安装。版本列表、`latest` 查询和旧版兼容源码仍使用 GitHub。

默认从 GitHub Releases API 读取官方文件名和 SHA-256。若镜像所在网络不能访问该 API，可在 `eui` 下按平台锁定摘要。下面是 v0.6.7 的 Windows x64 示例。

```json
{
  "version": "v0.6.7",
  "source": "https://mirror.example/eui",
  "sha256": {
    "windows-x64": "2423c80bc54b6fc2c45eb850f5caef9996ee6a1c3b37125dbe56b267df0fb61b"
  }
}
```

可用 `enm sdk installed --json` 查看已从可信来源安装的 SDK 的平台和归档摘要。锁定摘要后，该平台直接下载并校验，复用时对照安装记录。其他平台仍查询官方 API。升级 SDK 时请同步更新摘要。镜像下载或校验失败时会报错，不自动换源。

## 🪄 创建第一个应用

```powershell
enm init "My App" --path my-app
cd my-app
enm configure
enm build
```

程序通常位于（视构建工具而定）：

```text
my-app/build/default/Release/My_App.exe
```

生成的项目会记住创建时选择的 EUI-NEO 版本。以后即使你切换了全局 SDK，这个项目仍会继续使用原来的版本，除非手动修改 `enm-project.json`。

克隆已有项目或更新 `eui.version` 后，在项目目录运行 `enm sdk install --project .`，再运行 `enm configure` 和 `enm build`。已安装的版本会直接复用。

ENM 会按 SDK 的实际内容选择接入方式。提供 `eui_neo_configure_app()` 的新版 SDK 直接使用上游统一入口；只导出 `eui::neo` 的旧版 SDK 会自动下载并缓存同标签的上游源码，用其中匹配的 GLFW/SDL2 入口补齐构建。首次配置旧 SDK 需要联网，之后可以使用缓存离线构建；判断依据不是写死的版本号。

`enm configure` 从 `enm-project.json` 生成构建目录中的 `enm-config.cmake`。修改目标、项目版本、SDK 或工具链后请重新配置。应用窗口标题和页面 ID 的初始值写入 `src/app.cpp`，后续可单独修改。

`enm-project.json` 示例（schema 3）：

```json
{
  "schema": 3,
  "name": "My App",
  "version": "0.1.0",
  "target": "My_App",
  "eui": {
    "version": "v0.6.7",
    "source": "github",
    "requires": {
      "window_backend": "glfw",
      "render_backend": "opengl",
      "markdown": true,
      "modules": true
    }
  },
  "build_dir": "build/default",
  "toolchain": {
    "compiler": "msvc",
    "version": ">=19.44,<20"
  }
}
```

字段说明：

- `schema`：新项目使用 `3`。仍支持 `1` 和 `2`。旧项目要保存安装源或摘要时，将 `schema` 改为 `3`，其余字段可保留。
- `name`：应用名称。
- `version`：项目自身的版本号。
- `target`：CMake 目标名，通常由 `enm init` 根据 `name` 自动生成。
- `eui.version`：项目固定使用的 EUI-NEO SDK 版本。
- `eui.source`：可选，默认 `github`，也可填 HTTPS 镜像根地址。
- `eui.sha256`：可选，按平台填写 64 位十六进制 SDK 归档摘要。详见[更换 SDK 安装源](#更换-sdk-安装源)。
- `eui.requires` 可选，默认 `{}`。可声明 `window_backend`（`glfw` / `sdl2`）、`render_backend`（`opengl` / `vulkan`）、`markdown` 和 `modules`（布尔值）。ENM 核对预编译 SDK 导出的值。未声明的能力不限制，要求的能力缺失或无法确认时会报错。此配置不会重新编译 SDK。
- `build_dir` 指向项目内的构建目录，不能放在 `dist/` 下。构建、测试、部署和打包均使用该目录。
- `toolchain`：可选，约束编译器家族和版本。`compiler` 支持 `msvc`、`gcc`、`clang`；`version` 支持 `=`、`>=`、`<=`、`<`、`>` 及范围组合。

项目使用 EUI-NEO 官方外部应用接口，并将源码单独放在 `src/`：

```text
my-app/
├─ src/
│  └─ app.cpp
├─ tests/
│  └─ app_config_test.cpp
├─ CMakeLists.txt
├─ enm-project.json
└─ .gitignore
```

默认测试读取 `dslAppConfig()`，检查标题和页面 ID 非空、窗口尺寸为正。可以在 `tests/` 补充业务测试。

### 后续操作

```powershell
enm test
enm deploy
enm package --format zip
```

- `test`：单独构建测试程序，再通过 CTest 运行登记的测试；普通 `build` 不构建测试
- `deploy`：把程序、资源和需要随程序提供的文件整理到 `dist/`
- `package` 从构建结果独立打包，保留已有部署目录，附带 `.sha256`、应用及 SDK 版本信息和可用的上游许可证。需要额外资源时，请在 CMake 构建后将资源复制到可执行文件旁的 `assets/`。

## 🩺 关于环境检查

运行：

```powershell
enm doctor
```

`enm doctor` 检查已激活的 SDK。加上 `--project <目录>` 后，ENM 按项目清单检查 SDK 版本、摘要、功能要求和编译器约束。

- `doctor`、`doctor --deep` 和 `configure` 使用相同的编译器选择规则。Windows 默认使用 VS 2022 和 MSVC，锁定 GCC 或 Clang 时需要 Ninja。ENM 会检查所选编译器的最低版本并编译 C++17 程序，使用 MSVC 时还会检查 SDK 的 ABI 兼容性。
- CMake 最低版本取项目、SDK 和生成器要求的最高值。VS 2022 需要 CMake 3.21 及以上。ENM 使用 `ctest --test-dir`，因此需要 CTest 3.20 及以上。自 [EUI-NEO v0.5.9](https://github.com/sudoevolve/EUI-NEO/releases/tag/v0.5.9) 起不再检查 Xmake。
- 常规检查会核对 SDK 导出的目标、库文件和应用入口。使用 SDL2 或 Vulkan 时，ENM 还会编译并链接对应的最小程序。加上 `--deep` 可进一步验证完整 SDK 应用能否链接。

默认情况下 `enm doctor` 不会主动测试网络连接；只有当项目开启 `EUI_DEPS_MODE=fetch`，或使用的旧版 SDK 需要在线拉取上游源码补齐入口时，才会出现 `network` 检查。

常用形式：

```powershell
enm doctor                       # 常规检查
enm doctor --deep                # 配置并链接一个最小应用，验证 SDK 与本机工具链是否兼容
enm doctor --project ./my-app    # 根据项目推断后端依赖（如 SDL2 / Vulkan）
enm doctor fix                   # 列出缺失依赖并询问安装
enm doctor fix --yes             # 自动安装可自动处理的必需依赖，跳过可选项
enm doctor --project . --deep fix # 按当前项目修复，安装后重新执行深度检查
```

输出标记：

- `OK`：已找到并可使用
- `--`：可选项目未找到，通常不影响当前操作
- `!!`：需要处理的问题
- `++`：重跑检查确认后提示的本次 `fix` 已安装项
- `??`：暂时无法确认，例如 Visual Studio 正在安装或更新

如果提示 `vs-version` 或 `c++17` 不兼容，请先通过 Visual Studio Installer 更新 Visual Studio 2022 Build Tools，然后删除项目的 `build` 目录并重新构建：

```powershell
Remove-Item -Recurse -Force .\build
enm configure
enm build
```

## 🤖 GitHub Actions

在应用仓库根目录执行以下命令，生成 `.github/workflows/build.yml`。把工作流、`enm-project.json`、CMake 文件、源码和测试一起提交。

```powershell
enm ci init github --platform all --install-spec "git+https://github.com/MRoldL001/ENM.git@main"
```

也可以在创建项目时生成工作流。

```powershell
enm init "My App" --path my-app --ci github --install-spec "git+https://github.com/MRoldL001/ENM.git@main"
```

- 安装源必须能被运行器读取，并包含 ENM 0.4.0 或更高版本。示例跟随主分支。正式构建建议将 `main` 换成已发布的版本标签或完整提交 SHA。不要在地址里写令牌。
- 默认只构建生成工作流时的系统。`--platform all` 分别构建 Windows x64、Linux x64 和 macOS arm64。若项目锁定 MSVC，请使用 `--platform windows`。其他平台也需要上游提供匹配的 SDK 和可用的编译器。
- 推送、拉取请求和手动触发都会运行。CI 从当前提交的清单安装 SDK，再配置、构建、测试和打包。更改 `eui.version` 后无需重生成工作流。
- 在 Actions 运行页面下载各系统的产物。Windows 使用 ZIP，Linux 和 macOS 使用 tar.gz 保留可执行权限，均附 SHA-256。流程不会创建 Release，也不启动图形窗口。
- 应用位于子目录时，需要将工作流放到仓库根目录并调整工作目录和上传路径。

## 🔧 命令列表

### 全局参数

| 参数        | 说明                                          |
| ----------- | --------------------------------------------- |
| `--help`    | 显示帮助信息                                  |
| `--version` | 显示 ENM 版本号                               |
| `--home`    | 覆盖 ENM 状态目录（默认在各自系统用户目录下） |

### `enm doctor` — 环境检查

| 参数/子命令            | 说明                                                                                 |
| ---------------------- | ------------------------------------------------------------------------------------ |
| `--project <路径>`     | 指定项目目录，根据 `enm-project.json` 推断后端依赖，并只显示项目相关检查项           |
| `--deep`               | 配置并链接最小应用，验证 SDK 与工具链兼容性；配合 `--project` 时使用项目锁定的工具链 |
| `--json`               | 以 JSON 格式输出检查结果                                                             |
| `fix`                  | 进入依赖补全模式                                                                     |
| `fix --yes`            | 自动确认安装必需依赖；不能与 `--force` 同时使用                                      |
| `fix --force`          | 同时询问安装可选依赖；不能与 `--yes` 同时使用                                        |
| `fix --project <路径>` | 与 `doctor --project` 相同，用于 fix 模式                                            |
| `fix --deep`           | 与 `doctor --deep` 相同，用于 fix 模式                                               |
| `fix --json --yes`     | 自动修复后以纯 JSON 输出结果；`--json` 必须与 `--yes` 同时使用，否则直接拒绝执行     |

### `enm sdk` — SDK 管理

| 参数/子命令                    | 说明                                                                                          |
| ------------------------------ | --------------------------------------------------------------------------------------------- |
| `list [VERSION]`               | 从 GitHub Releases 查看版本列表；可指定单个版本                                               |
| `list --include-prerelease`    | 包含预发布版本                                                                                |
| `list --json`                  | 以 JSON 格式输出                                                                              |
| `installed`                    | 查看本机已安装的 SDK，不访问网络                                                              |
| `installed --json`             | 输出本机 SDK 的版本、平台、路径、安装源和 SHA-256                                             |
| `install [VERSION]`            | 下载、校验并安装 SDK；省略版本时默认 `latest`；若已有激活版本则保持原激活，首次安装时自动激活 |
| `install --project <路径>`     | 安装项目锁定的 SDK，不能同时指定版本                                                          |
| `install --source <源>`        | 本次使用 `github` 或 HTTPS 镜像地址                                                           |
| `install --include-prerelease` | 允许安装预发布版本                                                                            |
| `install --force`              | 允许重新下载已安装的版本                                                                      |
| `install --allow-unverified`   | 仅允许官方源在未提供摘要且项目未锁定摘要时继续安装                                            |
| `use VERSION`                  | 切换到已安装的某个 SDK 版本                                                                   |
| `path`                         | 输出当前激活 SDK 的本地路径                                                                   |
| `uninstall VERSION`            | 删除指定版本的本地 SDK                                                                        |
| `uninstall --force`            | 允许删除当前激活的 SDK                                                                        |

### `enm init` — 创建应用

| 参数                | 说明                                                        |
| ------------------- | ----------------------------------------------------------- |
| `NAME`              | 应用名称，会用于目录和项目配置                              |
| `--path <路径>`     | 指定项目创建目录，默认使用应用名                            |
| `--version <标签>`  | 固定使用的 EUI-NEO 版本，默认使用当前激活或最新版           |
| `--sdk-source <源>` | 将 `github` 或 HTTPS 镜像地址写入项目配置                   |
| `--force`           | 目录已存在时覆盖                                            |
| `--ci github`       | 同时创建 GitHub Actions 工作流                              |
| `--install-spec`    | 与 `--ci github` 一起使用，指定 CI 中安装 ENM 的 pip 源地址 |
| `--platform`        | 指定 CI 平台，选项与 `ci init github` 相同                  |

### `enm configure` / `enm build` / `enm test`

| 参数               | 说明                                                                 |
| ------------------ | -------------------------------------------------------------------- |
| `--project <路径>` | 指定项目目录，默认在当前目录查找                                     |
| `--force`          | 忽略 toolchain 与 EUI SDK 版本不匹配警告，继续构建                   |
| `-- <额外参数>`    | `--` 之后的所有参数原样传给 CMake（configure/build）或 CTest（test） |

### `enm lock-compiler` — 锁定编译器

检测当前可用编译器，只列出满足 EUI-NEO 最低版本要求（MSVC ≥19.29、GCC ≥12、Clang ≥14）的选项，将选中的编译器家族和版本写入 `enm-project.json` 的 `toolchain` 字段。检测到多个编译器时会提示选择。

### `enm deploy` — 整理运行文件

| 参数                   | 说明                         |
| ---------------------- | ---------------------------- |
| `--project <路径>`     | 指定项目目录                 |
| `--destination <路径>` | 自定义输出目录，默认 `dist/` |
| `--binary <文件名>`    | 显式指定要部署的主程序名     |
| `--force`              | 输出目录已存在时覆盖         |

### `enm package` — 打包

| 参数                | 说明                     |
| ------------------- | ------------------------ |
| `--project <路径>`  | 指定项目目录             |
| `--binary <文件名>` | 显式指定要打包的主程序名 |
| `--format zip`      | 输出 ZIP 格式（默认）    |
| `--format tar.gz`   | 输出 tar.gz 格式         |

### `enm ci` — CI 配置

| 参数/子命令             | 说明                                               |
| ----------------------- | -------------------------------------------------- |
| `init github`           | 创建 GitHub Actions 工作流                         |
| `--project <路径>`      | 指定项目目录                                       |
| `--install-spec <地址>` | 必填，CI 可访问的 ENM pip 安装源                   |
| `--platform`            | `host`（默认）、`windows`、`linux`、`macos`、`all` |
| `--force`               | 覆盖现有 `build.yml`                               |

### `enm about` — 关于

显示 ENM 的版本号、维护者与许可证信息

---

每个命令都可以使用 `--help` 查看完整选项，例如：

```powershell
enm sdk install --help
```

## 🧩 给开发者

从源码参与开发时可使用：

```powershell
python -m pip install -e .
python -m unittest discover -s tests -v
```

## ⚠️ 当前状态

- ENM 仍处于实验阶段。版本历史及升级说明见[更新日志](CHANGELOG.md)。
- 主要在 Windows x64 上进行了实际验证
- Linux 与 macOS 支持尚未经过同等程度的测试
- `enm doctor fix` 可尝试一键安装部分依赖（CMake、Ninja、项目指定的 EUI-NEO SDK、Linux 系统库等），但编译器、Visual Studio、Vulkan SDK 等仍可能需要手动安装；加 `--yes` 自动确认必需依赖
- 不会为发布包签名，也不会制作 MSI 等系统安装包
- 上游预编译 SDK 仍可能与本机编译器不兼容，ENM 会尽量提前提示

## 📄 非官方声明

ENM 是由独立开发者制作的第三方工具，与 EUI-NEO 作者没有隶属、授权或官方合作关系。EUI-NEO 的名称、代码和发布文件归各自权利人所有。

## 📜 许可证

ENM 使用 [MIT + NO CLAUDE License（MITNC-1.0）](LICENSE)。该许可证公开源码，排除 Anthropic, PBC 及条款所列相关方，不属于 OSI 批准的开源许可证。EUI-NEO 及其依赖仍使用各自的许可证。
