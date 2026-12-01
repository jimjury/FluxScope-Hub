# 开源交互参考

检索日期：2026-11-27。

- https://panel.holoviz.org/en/docs/latest/tutorials/basic/build_streaming_dashboard.html
- https://panel.holoviz.org/reference/indicators/Trend.html
- https://gradio.app/guides/streaming-outputs
- https://docs.bokeh.org/en/latest/docs/user_guide/basic/data.html

参考持续更新曲线、当前值指示器、控制与输出分离。实际实现标准库HTTP服务与原生HTML/CSS/Canvas，不依赖Node构建或CDN，没有复制这些项目代码或界面资源。

视觉：森林绿/暖灰仪器控制台、明暗主题、等宽数字、玻璃显示屏；左侧控制、中央轨迹、右侧读数、底部传输控制。动效仅表示回放，不替代真实推理状态。

## 1.0.2交互复核

- Chart.js按索引提示：https://www.chartjs.org/docs/latest/samples/tooltip/interactions.html
- Chart.js横轴选择：https://www.chartjs.org/docs/latest/configuration/interactions.html
- NN/g可用性原则：https://media.nngroup.com/media/articles/attachments/Heuristic_Summary_Letter_compressed.pdf

应用要点：按最近横轴位置同时显示两条曲线的值；悬停与固定状态明确，Esc可退出；减少重复说明，不隐藏必要的单位、字段和错误信息；名称与选择关联一致；删除提供确认且可恢复，活动运行禁止删除；不以显示格式改变真实结果。实现仍为本地Canvas，没有新增网络依赖。
