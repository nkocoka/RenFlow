# 参与 RenFlow

感谢你对 RenFlow 项目的关注。这个项目的目标不是复刻 Git 平台，而是让视觉小说制作组的工作流更直观、更可协作。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install pytest httpx
python -m uvicorn app.main:app --reload
```

应用会在 `./data/` 生成演示数据。若要重置本地数据，停止服务后删除 `data/` 再启动即可。

## 测试

```bash
python -m pytest
```

修改数据库 schema、权限矩阵、上传逻辑或构建解压逻辑时，请补充对应测试。

## 代码约定

- Python 使用 4 空格缩进，类型注解优先；
- 路由层只做参数校验、权限检查与响应；复杂领域查询放在 `app/services.py`；
- 新能力必须在 `app/permissions.py` 中显式声明，并在 API 层调用 `require_permission`；
- 所有写操作必须有 CSRF 校验；
- 所有用户输入在模板中依赖 Jinja 自动转义；动态 JS 插入使用转义工具或 `textContent`；
- 上传新类型前先确认不会造成 XSS / 代码执行风险；
- 前端保持无构建链：原生 HTML/CSS/JS，便于自托管和贡献。

## 提交 PR

1. Fork 并创建 feature branch；
2. 保持提交聚焦，说明动机、用户影响与测试方式；
3. 运行 `python -m pytest`；
4. 如修改 UI，请附上桌面与移动端截图；
5. 更新相关文档（README、docs/）；
6. 不提交 `data/`、`.env`、测试截图等运行产物。

## 适合贡献的方向

- Ren'Py Web 导出的真实兼容性测试；
- 独立构建域名的安全隔离方案；
- 版本对比（图片 diff、音频波形）；
- 里程碑、任务依赖与日历；
- PostgreSQL / 对象存储后端；
- 可访问性（键盘操作、对比度、屏幕阅读器）；
- 中英文文档和界面翻译。

## 行为准则

请保持尊重、具体。技术分歧请用复现步骤和测试讨论。欢迎来自实际制作组的反馈：你们的工作流才是这个项目存在的理由。
