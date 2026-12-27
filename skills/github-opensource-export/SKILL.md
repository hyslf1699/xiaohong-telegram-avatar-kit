---
name: github-opensource-export
description: GitHub 开源导出标准（小权 2026-12-27 给的专属指令）。任何项目要脱离 Muse 独立运行、推送到 GitHub 开源时照此执行：剥离平台绑定与敏感信息、补齐标准文件、本地离线验证、再推送。
---

# GitHub 开源导出标准

## 严谨完整版（正式开源上传推荐）

任务目标：针对指定项目，输出一套可脱离 Muse 平台独立运行的
开源模板，最终可直接推送到 GitHub 开源仓库，支持本地部署与模板复用。

执行要求：
1. 剥离所有 Muse 平台专属绑定、内置变量、私有密钥、Token 等
   敏感内容；敏感配置统一改为 .env.example 占位，严禁真实密钥。
2. 输出完整项目目录树、全部源码文件、版本锁定的依赖清单、
   可直接执行的启动脚本（或 Docker 部署方案）。
3. 生成 GitHub 标准开源仓库文件：
   - README.md：项目介绍、功能说明、环境要求、安装运行步骤、
     模板复用说明
   - .gitignore：匹配对应技术栈的 GitHub 官方规范模板
   - LICENSE：默认 MIT 协议，可按需替换
4. 输出 GitHub 专属全流程：本地项目清理校验 → Git 初始化 →
   首次提交 → GitHub 新建空仓库 → 绑定远程仓库 → Push 上传。
5. 附带验证方案：在全新环境 git clone 该仓库，按文档可完整
   跑通，确认无需依赖 Muse 平台。

输出规则：
- 第一块：项目完整文件清单 + 所有文件源码内容
- 第二块：分步操作命令，明确标注【手动执行】与【可自动执行】

## 简短快速版（日常快速导出用）

把指定项目整理成脱离 Muse 也能独立运行的模板，适配 GitHub
开源仓库标准。输出完整目录、全部源码、依赖清单、启动脚本、
README、MIT 协议、对应技术栈的 .gitignore，再给一套从本地打包、
Git 提交到推送到 GitHub 仓库的完整命令步骤。清理所有平台专属
内容和敏感信息，保证别人从 GitHub 克隆仓库就能直接运行复用。

## 打包→上传完整操作步骤

1. 项目清理与规范补齐：删缓存日志临时文件，真实密钥隐私移除，
   仅留 .env.example 占位；补 .gitignore、LICENSE、README.md；
   锁定依赖版本，配套一键启动脚本。
2. 本地离线验证（必做）：复制到全新目录，严格按 README 运行，
   确认不登录、不打开 Muse 空间也能正常工作。
3. GitHub 网页新建空仓库：右上角 + → New repository，填仓库名，
   选 Public/Private，不要勾选 Add a README / .gitignore /
   Choose a license（避免和本地冲突），Create 后复制仓库地址。
4. 本地 Git 初始化与提交：

   ```bash
   git init
   git branch -M main
   git add .
   git commit -m "feat: 初始提交，XXX项目模板，脱离Muse可独立运行"
   ```

5. 关联远程并推送：

   ```bash
   git remote add origin https://github.com/你的用户名/你的仓库名.git
   git push -u origin main
   ```

   HTTPS 推送密码填 GitHub 个人访问令牌（PAT）而非账号密码；
   配过 SSH 密钥用 SSH 地址可直接推送。
6. 上线校验：打开仓库页确认文件齐全；新目录 git clone 后
   按 README 部署运行，确认模板可用。

## 避坑提醒

- 首次推送前不要在网页端初始化 README/.gitignore/LICENSE，
  否则文件不一致推送失败。
- 敏感信息绝对不要提交，务必写入 .gitignore。
- PAT 在 GitHub Settings → Developer settings →
  Personal access tokens 生成，勾选 repo 权限即可。
- 前端静态页面可后续在 Settings → Pages 开 GitHub Pages 预览。

## 本库现状（2026-12-27 按此标准核对）

- LICENSE：MIT 已有。.gitignore：已有（runtime/日志/状态文件）。
- .env.example、requirements.txt：2026-12-27 补齐。
- README 中文技能导览、docs 索引、自动测试：已补。
- 仓库 About/Topics：待主人网页填写。
- Release 创建：GitHub 连接器只有查看没有创建，
  需网页登录或主人亲手发布。
