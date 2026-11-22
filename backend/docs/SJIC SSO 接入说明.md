# SJIC SSO 接入说明

## 三方职责

- **宿主前端**：用户点击「进入 SJIC」后，向宿主后端申请登录断言，再把断言提交给 SJIC；收到 SJIC 登录凭证后保存并跳转。
- **宿主后端**：验证用户已登录且有权限进入 SJIC；使用双方约定的共享密钥签发短时断言。共享密钥只放在后端，不能返回给前端。
- **SJIC**：验证断言签名和有效期；验证通过后签发 SJIC 自己的登录 JWT。所有 SSO 用户在 SJIC 中均为 `customer`。

## 双方约定

宿主后端与 SJIC 后端配置**同一个** `SSO_SHARED_SECRET`: `QHYFZuDvXOGgxXQu16eV48U4lR0HzUuGzJUP09rZ6W0=`，值由双方安全地约定并传递。建议使用至少 32 字节的随机值。不得将该值写入前端代码或发给浏览器。

## 宿主后端：生成断言

宿主后端提供一个需登录才能访问的接口，例如 `POST /api/sso/sjic-assertion`。该接口验证当前用户有权进入 SJIC 后，按以下格式生成 HS256 JWT，并返回 `{"assertion":"<JWT>"}`：

JWT Payload 示例：

```json
{
  "sub": "host-user-123",
  "iat": 1795388400,
  "exp": 1795388445
}
```

- `sub`：宿主用户稳定、唯一的 ID，最多 64 个字符。
- `iat`：签发时间，Unix 时间戳（秒）。
- `exp`：过期时间，Unix 时间戳（秒）；与 `iat` 相差不超过 60 秒。
- 签名算法：`HS256`；签名密钥：双方约定的 `SSO_SHARED_SECRET`。

Python 生成示例（宿主后端执行，需安装 `PyJWT`）：

```python
from datetime import datetime, timedelta, timezone
import jwt

now = datetime.now(timezone.utc)
assertion = jwt.encode(
    {
        "sub": current_user.stable_id,
        "iat": now,
        "exp": now + timedelta(seconds=45),
    },
    SSO_SHARED_SECRET,
    algorithm="HS256",
)
return {"assertion": assertion}
```

`SSO_SHARED_SECRET` 从宿主后端的环境变量或密钥管理系统读取。不要把它放进上述接口的响应。

## 宿主前端：登录 SJIC

将 `SJIC_URL` 替换为 SJIC 地址。`/api/sso/sjic-assertion` 是宿主后端提供的接口：

```javascript
async function openSjic() {
  const hostResponse = await fetch('/api/sso/sjic-assertion', {
    method: 'POST',
    credentials: 'same-origin',
  });
  if (!hostResponse.ok) throw new Error('获取 SJIC 登录断言失败');
  const { assertion } = await hostResponse.json();

  const sjicResponse = await fetch(`${SJIC_URL}/api/sso/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ assertion }),
  });
  if (!sjicResponse.ok) throw new Error('SJIC 登录失败');
  const session = await sjicResponse.json();

  localStorage.setItem('token', session.token);
  localStorage.setItem('username', session.username);
  localStorage.setItem('user_role', session.role);
  window.location.assign(`${SJIC_URL}/dashboard`);
}
```

## SJIC 接口

`POST {SJIC_URL}/api/sso/login`

请求：

```json
{ "assertion": "<宿主后端签发的 JWT>" }
```

成功响应：

```json
{
  "token": "<SJIC 登录 JWT>",
  "username": "host-user-123",
  "role": "customer"
}
```

该短时断言在有效期内可能被重复使用；SJIC 登录 JWT 按现有前端方式保存在 `localStorage`。
