<p align="center">
  <a href="https://milaagent.com"><img src="assets/readme/hero.png" alt="Mila Agent —— 面向成长型团队的开源 AI 智能体" width="830"></a>
</p>

<h1 align="center">Mila Agent</h1>

<p align="center"><b>面向成长型团队的开源 AI 智能体。</b><br>
Mila 像团队成员一样工作：你在团队群里给她一个任务，她会做到底，遇到重要的事先问你。<br>
她分配任务、跟踪轮到谁，并给负责人早上的计划和晚上的总结。</p>

<p align="center">
  <a href="#快速开始"><b>▶ 自己安装</b></a> &nbsp;·&nbsp;
  <a href="https://t.me/mila_gpt_bot?start=diag_site_en"><b>和 Mila 聊聊（英文）</b></a> &nbsp;·&nbsp;
  <a href="https://milaagent.com"><b>milaagent.com</b></a>
</p>

<p align="center">
  <a href="docs/THREAT-MODEL.md">威胁模型</a> ·
  <a href="docs/README.md">文档</a> ·
  <a href="https://github.com/shakhruz/mila-agent/discussions">社区</a>
</p>

<p align="center">
  <a href="https://github.com/shakhruz/mila-agent/tags"><img src="https://img.shields.io/github/v/tag/shakhruz/mila-agent?sort=semver&label=version" alt="Latest version"></a>
  <a href="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml"><img src="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>中文</b> · <a href="README.ru.md">Русский</a> · <a href="README.uz.md">Özbekça</a></p>

---

## 为什么适合成长型团队

团队变大之后，一切仍然要经过负责人：问题、审批、"帮忙看一眼"、带新人。Mila 接手其中的数字化部分。

## 今天已经能用

- **共同所有人。** 一个业务可以有多位所有人；审批卡片会发给所有人，第一个点的人做决定。
- **群聊里的团队。** 负责人按 Telegram id 把人加进来；每个群单独设置模式——Mila 主持聊天、被 @ 时回答，或只旁观。群里的陌生人最多从一条没有工具的独立通道得到简短回复；机器人私聊里的陌生人暂时不回复。
- **对具体文本的审批。** 在群发或付费生成之前，Mila 会请你对这段确切的文本点一下"同意"。在笔记本上安装时，这是技能规则。在 Mila Agent 容器中，卡片由一个独立进程绘制：它只接受你的点击，并记录日志。在那里，你可以为付费生成开启一项长期许可：最长 7 天，每天最多 10 美元。两者目前都还不是完整的代码锁（#9）。你已连接的聊天中的普通回复无需询问即可发出。
- **承诺台账。** 每个任务和承诺都连同证据记录下来；"完成"必须有证据。
- **负责人的今日看板。** 早上的计划、谁在等谁、晚上的总结——在负责人的私聊里。
- **会自己演练恢复的备份。** `mila backup` 每晚保存无法以其他方式恢复的内容；每周日把备份真正解开到一个临时目录里，其余几晚做轻量检查。`mila doctor` 用一行告诉你上一次完整演练是什么时候。被遮盖的个人数据的密钥单独备份，从不和归档放在一起。
- **记忆里的个人数据被遮盖。** 电话号码、银行卡号等以标签保存；密钥与记忆分开存放（[pd-vault](skills/pd-vault/)）。
- **多台设备共用一份记忆——第一个可用版本。** 卡片是带来源的事件；`mila memory sync` 交换它们，所有者可以写入和删除任何卡片，团队成员在旁边补充而不是覆盖，`mila memory find` 用来搜索。
- **在你自己的服务器上。** Docker 镜像：会话、密钥和 Telegram 接收端在不同的用户下运行（[隔离](docs/ISOLATION.md)）；代码采用 Apache-2.0。
- **按规则使用 Claude。** 一个 Claude 订阅登录只属于一个人（[安全](SECURITY.md)）；团队请使用你自己的 Anthropic API 密钥。

## 两个版本

- **Mila Agent** —— 开源核心，Apache-2.0，就在这里。开源核心将为每个团队提供（现在已能用的见「今天已经能用」，每部分的进度见路线图）：概览（数据、目标、团队）· 日志（谁、做了什么、
  何时，附证据）· 决策（带选项的问题，一键"同意"）· 任务与跟进 · 客户（卡片、漏斗、付款——基础版）· 周报 ·
  团队与权限 · 与 Mila 聊天并启动流程（操作就是聊天里的按钮，无需表单）。
- **Mila Enterprise** —— 为企业定制：财务、仓储、项目、行业模块、对接外部 CRM 和财务系统、SSO、按客户业务定制的
  模块，以及落地实施本身。

## 路线图

核心模块的顺序已与 CTO 商定。目前状态：

1. **团队记忆** —— 每个聊天有自己的上下文和卡片，历史折叠进卡片，每个人有自己的保险箱 —— *进行中*（第一个可用版本：多台设备共用一份记忆，v1.7.16）
2. **按聊天计算费用** —— 每一轮：聊天、模型、token、价格 —— *进行中*
3. **统一登录和网页聊天** —— 应用和网页聊天共用一个账号 —— *进行中*
4. **决策** —— 带选项的问题，一键"同意" —— *今天已可用*（Telegram）；面板视图 —— 下一步
5. **任务** —— 有执行人（人或 AI 智能体）、期限和状态 —— *部分可用*；执行人 —— 下一步
6. **日志** —— 谁做了什么，附证据 —— *部分可用*；统一视图 —— 下一步
7. **客户** —— 卡片、漏斗、付款 —— *下一步*
8. **概览和报告** —— *部分可用*（今日看板）；其余 —— 下一步
9. **团队与权限** —— 所有人、管理员、成员、观察者 —— *下一步*
10. **新成员入职** —— 邀请、角色、介绍、清单 —— *下一步*

以后：桌面应用——一键启动和登录。

## 快速开始

约需 5 分钟。你需要：Claude Code（以及 Claude 订阅或 API 密钥）、[Bun](https://bun.sh)、git。不需要机器人 token——机器人会在诞生页面上一键创建。

```sh
curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash
```

该命令会检查 Claude Code、Bun 和 git，把套件克隆到 `~/mila`，并安装 Telegram 插件 `mila-telegram`。

然后运行 `mila`：在 Mila 诞生之前，它会在你自己的电脑上打开诞生页面（`mila birth` 打开的是同一个页面）——在 Telegram 里一键创建她的机器人并粘贴出生代码（机器人通过我们的母机器人创建，因此它的 token 会经过我们的服务器一次；也可以用你自己的 BotFather token，它只留在你的电脑上），登录 Claude，打开你的机器人完成配对，页面就会显示她的证书。页面只监听 `127.0.0.1`，使用一次性地址，完成后自行关闭。`mila onboard` 仍可在终端里完成同样的事。三步，每一步都会检查：

```sh
mila onboard
```

1. **机器人 token** —— 隐藏输入，由 Telegram 验证，以 600 权限保存。
2. **Claude** —— 如果尚未登录，会打开 Anthropic 自己的登录页面；Mila 看不到登录信息。
3. **配对** —— 你会得到一个 6 位验证码，从 Telegram 发给你的机器人；你就成为主人（白名单 + `OWNER_ID`）。

之后运行 `mila` 启动。诞生之后，Mila 会在后台自己工作：终端窗口可以关闭。电脑重启后，在你重新登录系统时她会启动。在 Linux 服务器上，要让她在没有登录的情况下也运行：`loginctl enable-linger <用户名>`。停止用 `mila stop`。`mila onboard --check` 只显示三步状态，不做任何更改。机器人没有反应时，运行 `mila doctor`。

**Mila 需要什么。** 一个 Telegram 机器人：Mila 住在 Telegram 里——私信、群组和你的公开机器人。Claude Code 加上你自己的 Claude 套餐或 API 密钥：Mila 基于 Claude 打造。一台常开的电脑或服务器：它运行时 Mila 就在工作。支持 macOS 和 Linux；Windows 通过 WSL。Claude Code 的频道功能是新功能，所以启动器目前用开发标志开启它（见快速开始）。

## Claude —— 遵守 Anthropic 的规则

- Mila 运行在普通、未经修改的 Claude Code 上，与 Anthropic 发布的版本完全一致。
- 由你本人登录，且只在 Anthropic 的页面登录：使用你自己的 Claude 套餐或你自己的 Anthropic API 密钥。Mila 不复制、不保存你的登录信息和 token；你自己也不要把 OAuth token 复制到任何地方。
- 你的套餐只供你本人使用。给你的机器人写消息的客户和访客，通过 API 密钥服务，费用由密钥所有者承担。
- 为你配置 Mila 的合作伙伴不会用自己的订阅为你服务，不为你的 Claude 付费、不转售、不代为中转，也不收集登录信息。

来源：[Claude Code — legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)。

## 社区

<!-- Discord: badge + invite link go here when the invite is ready -->
提问、分享想法、展示你的 Mila 在做什么：[GitHub Discussions](https://github.com/shakhruz/mila-agent/discussions)。问题反馈：[Issues](https://github.com/shakhruz/mila-agent/issues)。

完整说明见 [English README](README.md)（英文）、[docs/README.md](docs/README.md)（英文）和 [docs/REFERENCE.md](docs/REFERENCE.md)（英文）。

Mila Agent 由 MILAGPT 打造 —— [milagpt.io](https://milagpt.io)
