<!-- astrbot_plugin_resource_watch · 请保留适用项并填写真实证据；不适用标记 N/A 并说明理由。 / Keep applicable items; explain N/A and unrun checks. -->

## 变更说明 / Summary

<!-- 为什么改、改了什么、关联 Issue；不要在公开 PR 中披露敏感漏洞或凭据。 -->

## 影响范围 / Impact

<!-- 受影响模块、兼容性、配置/数据/接口迁移、回滚方式；无影响请说明。 -->

## 验证 / Verification

| 检查或命令 / Check or command | 结果 / Result | 证据、环境或未运行原因 / Evidence or limitation |
| --- | --- | --- |
| | | |

## 项目专项检查 / Project-specific checks

- [ ] 线路判据：HTTP 200 不等于内容正确，验证 hash/Range/证书、同源规则、未知状态与配置快照降级。
- [ ] 告警：窗口、去重、上游抑制、恢复、静音及逐接收者复核；持久化异常不丢通知。
- [ ] AstrBot 适配：模拟发送、确认绑定与权限、消息降级；提交成功不能宣称真实送达。
- [ ] 按现行 README 运行离线替身测试和内容卫生守卫；示例仅用保留地址，不提交真实会话、线路、凭据或配置。

## 通用检查 / Common checklist

- [ ] 变更与文档、配置、测试及实际行为一致；已列明兼容性、风险和未验证项。
- [ ] 遵循本仓库现行提交、署名、签名与分支要求；未绕过测试或安全门禁。
- [ ] 未引入凭据、个人敏感数据、未经授权的第三方素材；新增第三方内容已记录来源及有效许可。

<!-- 提交贡献适用本仓库标准开源协议：第一方源码为 LGPL-3.0-only（LICENSE），docs-site/ 原创文档同时适用 CC BY-SA 4.0；引入第三方组件或资产请按 CONTRIBUTING.md 与 ASSETS_LICENSES.md 记录来源及原有效许可。 -->
