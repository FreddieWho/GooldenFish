# XACP 真实账号接入指南

## 概述

本指南帮助你将 XACP 系统接入真实的闲鱼账号，实现自动化运营。

## 前置条件

1. 已安装 Python 3.11+ 和 Node.js 18+
2. 已克隆 XACP 项目
3. 已安装依赖：`pip install -r backend/requirements.txt`
4. 已安装 goofish-cli：`pip install goofish-cli`

## 步骤 1: 获取闲鱼登录态

### 方式 A: 从浏览器自动导入（推荐）

1. 在 Chrome/Edge/Brave 等浏览器中登录 https://www.goofish.com
2. 确保登录状态正常（能看到个人主页）
3. 运行以下命令导入登录态：

```bash
# 自动从浏览器导入
goofish auth login

# 或指定浏览器
goofish auth login --browser chrome
```

### 方式 B: 手动导出 Cookie

1. 在浏览器中打开 https://www.goofish.com
2. 按 F12 打开开发者工具
3. 切换到 Application → Cookies
4. 复制以下关键 cookie：
   - `unb` (用户ID)
   - `_m_h5_tk` (登录token)
   - `tracknick` (昵称)
5. 创建 JSON 文件 `~/goofish-cookies.json`：

```json
{
  "unb": "你的用户ID",
  "_m_h5_tk": "你的登录token",
  "tracknick": "你的昵称",
  "cookie2": "其他cookie",
  "sgcookie": "安全cookie"
}
```

6. 导入：

```bash
goofish auth login ~/goofish-cookies.json
```

### 方式 C: 扫码登录

```bash
goofish auth login --qr
```

## 步骤 2: 验证登录状态

```bash
goofish auth status
```

应该看到类似输出：

```json
{
  "unb": "2214350705775",
  "tracknick": "你的昵称",
  "nick": "你的昵称",
  "valid": true,
  "h5_token_exp": "2026-04-21T20:30:00+08:00"
}
```

## 步骤 3: 配置 DeepSeek API

1. 编辑 `.env` 文件，填入你的 DeepSeek API Key：

```bash
DEEPSEEK_API_KEY=your-deepseek-api-key-here
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

2. 获取 API Key:
   - 访问 https://platform.deepseek.com/
   - 注册并登录
   - 在 API Keys 页面创建新的 API Key
   - 复制 API Key 到 `.env` 文件

## 步骤 4: 启动服务

### 开发模式

```bash
# 启动后端
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 启动前端（新终端）
cd frontend
npm run dev
```

### Docker 模式

```bash
docker-compose up -d
```

## 步骤 5: 测试连接

1. 访问 http://localhost:5173 打开前端
2. 登录系统（默认用户名: admin, 密码: admin）
3. 进入 "适配器" 页面
4. 选择 "goofish" 适配器
5. 点击 "健康检查" 验证连接

## 步骤 6: 开始使用

### 自动回复测试

1. 进入 "会话" 页面
2. 选择一个会话
3. 系统会自动使用 AI 生成回复

### 商品管理

1. 进入 "商品" 页面
2. 可以查看、发布、下架商品

### 订单管理

1. 进入 "订单" 页面
2. 可以查看订单状态、确认发货

## 常见问题

### Q: 登录态失效怎么办？

A: 重新运行 `goofish auth login` 导入最新的登录态。

### Q: WebSocket 连接失败？

A: 检查网络环境，确保可以访问 `h5api.m.goofish.com`。

### Q: AI 回复不准确？

A: 调整 `.env` 中的 `AI_MIN_CONFIDENCE` 参数，降低阈值可以让 AI 更积极回复。

### Q: 如何添加多个账号？

A: 目前 XACP 支持单账号，多账号功能需要修改适配器实现。

## 安全注意事项

1. **不要分享你的 Cookie 文件** - 它相当于你的登录密码
2. **定期更新 Cookie** - 建议每周重新导入一次
3. **使用本地网络** - 在 Tailscale 网络内使用更安全
4. **限制并发** - 已配置为最多 2 人同时使用

## 技术支持

如有问题，请查看：
- 项目 README.md
- XACP_AUTOMATION_FRONTEND_BACKEND_SPEC_v0.2.md
- 各适配器源码
