---
title: TikTok 视频下载器
emoji: 🎬
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# TikTok 视频下载器

输入 TikTok 用户主页链接（例如 `https://www.tiktok.com/@meharwrites8776`），浏览该用户的所有视频，并通过勾选 / 全选批量下载到本地。

## 功能

- 输入 TikTok 用户主页链接、`@username` 或裸 `username` 均可
- 列出该用户所有视频（封面、标题、时长、播放/点赞数）
- 默认全选，支持单选 / 反选 / 全选切换
- 批量下载选中视频到 `downloads/<用户名>/` 目录
- 实时下载进度（SSE 流式更新）与失败列表

## 技术栈

- 后端：Python + Flask + [yt-dlp](https://github.com/yt-dlp/yt-dlp)（TikTok 用户页作为播放列表抓取）
- 前端：原生 HTML / CSS / JavaScript

## 安装与运行

> 注意：本机 Homebrew 的 Python 3.14 与系统 `libexpat` 存在兼容性问题，因此使用系统自带的 `python3`（Xcode 提供的 3.9）创建虚拟环境。

```bash
cd tiktok
python3 -m venv .venv39
.venv39/bin/pip install -r requirements.txt
.venv39/bin/python app.py
```

启动后访问：<http://127.0.0.1:5173>

## 使用方法

1. 在输入框粘贴 TikTok 用户主页链接，例如 `https://www.tiktok.com/@meharwrites8776`
2. 点击「获取视频列表」
3. 视频以网格展示，默认全选；可点击单个视频卡片切换选中，或用「全选 / 反选」批量操作
4. 点击「下载选中视频」，下方进度条实时显示下载进度
5. 下载完成的文件保存在 `downloads/<用户名>/` 目录

## 目录结构

```
tiktok/
├── app.py              # Flask 后端（API + yt-dlp 调用）
├── requirements.txt
├── templates/
│   └── index.html      # 页面结构
├── static/
│   └── app.js          # 前端逻辑
└── downloads/         # 下载的视频（按用户名分目录）
```

## 说明

- TikTok 对未登录抓取有频率限制，若获取失败可稍后重试。
- yt-dlp 会尽力获取最高清晰度视频。
- 本工具仅供个人学习使用，请遵守 TikTok 的服务条款与当地法律。
