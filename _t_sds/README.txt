课程学习系统 —— 静态站点
==========================

把这个文件夹整个传到任意静态托管即可：
  · Nginx / Apache（内网机器）
  · GitHub Pages
  · Cloudflare Pages
  · 阿里云 OSS / 腾讯云 COS 静态托管

注意：
  · 必须通过 http:// 或 https:// 访问，双击打开不行
    （浏览器安全策略会拦掉 data.json 的读取）
  · 想要双击可用，改用 python package.py --single-file
  · 视频默认不包含在这个包里，用户自己下载后用页面上的 📁 选
