# 渡线 RouteDesk

Windows 与 macOS 的中文桌面代理客户端。随包提供 Mihomo v1.19.33。默认只监听本机端口，首次启动使用直连示例。公开包不提供代理节点。

从 [GitHub Releases](https://github.com/colaoooo/colaoooo/releases) 获取 Windows x64 安装程序或便携包、Apple Silicon 或 Intel Mac 磁盘映像。Windows 安装程序支持按用户安装与卸载。macOS 将应用拖入“应用程序”。预览版使用普通 Windows 构建和 macOS 本地签名，尚无发布者代码签名或 Apple 公证。

## 使用

1. 打开 **配置与节点**。可导入 YAML、粘贴节点分享链接、导入 Base64 订阅文本，或从 HTTPS 地址获取订阅并手动更新。
2. 双击节点可编辑 YAML 字段，也可新增或移除节点。保存会校验整个配置并生成本地副本。保留订阅关联时，使用“更新订阅”重新获取远端配置。
3. 打开 **连接**，选择端口或 TUN，点击连接。本机端口默认是 `127.0.0.1:17897`，支持 HTTP 和 SOCKS5。Windows 可选择临时设置系统代理，macOS 可在使用代理的应用中手动填写地址。选好策略组和节点后点击“应用节点”。
4. **路由诊断**显示系统对公共 IPv4 和 IPv6 目标选择的网卡。TUN 需要网卡管理权限；在已有 VPN/TUN 时先断开冲突设备。若双栈路由检查失败，应用撤回本次 TUN 启动。诊断仅反映所测目标和当时的路由。

## 兼容范围

支持内联 Mihomo 节点、规则、选择组、DNS 策略，以及常见的 SS、VMess、VLESS、Trojan、Hysteria2 分享链接。支持逐行和整订阅 Base64 两种文本形式。扩展传输参数、YAML 锚点、脚本、外部规则提供器等暂不支持。高级参数可尝试使用自包含 YAML；仅导入可信配置。示例位于 [examples](examples)。

Windows 使用用户 DPAPI；macOS 在登录钥匙串中保存配置加密密钥。连接期间内核需要可读的临时 YAML。程序关闭时清理会话文件，异常退出后于下一次启动回收。程序仅通过回环地址及随机令牌访问自己的内核。

## 开发与验收

在 Windows 或 macOS 本机安装带 Tk 的 Python 3.12。以下命令从仓库根目录执行。Windows 安装包还需 Inno Setup 6，macOS 磁盘映像使用系统自带的 hdiutil。

```text
python -m pip install -r requirements-build.txt
python build-tools/vendor.py
python -m unittest discover -s tests -v
python app.py
python build-tools/package.py
python build-tools/package_smoke.py
```

为减少平台间差异，公开包由各平台原生 runner 构建。GitHub Actions 会从实际安装程序或磁盘映像启动桌面程序，检查内核控制器和选择器。可在 [Actions](https://github.com/colaoooo/colaoooo/actions/workflows/routedesk.yml) 查看各平台记录。详细范围、验收标准和组件设计见 [工程设计](design/工程设计.html)。

## 第三方组件

[Mihomo](https://github.com/MetaCubeX/mihomo/releases/tag/v1.19.33) 以独立进程运行。构建脚本校验对应平台的上游二进制 SHA-256，并将上游源代码归档及许可证随包分发。Python、Tk、PyYAML、PyInstaller 等的许可随包附上。应用本身的公开发布不改变第三方组件的许可。
