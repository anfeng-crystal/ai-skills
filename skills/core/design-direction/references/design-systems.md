# 六套前端设计规范摘编

从项目最常见的操作选读相关章节。先看已有组件能否完成任务，再比较候选方案在同一内容、视口和状态下的差异。例如同样是列表，逐条核对金额要看列与密度，边读边批注要看分栏、焦点与返回路径。为同一产品界面选定一套主规则。已有品牌语言或原创作品可以只借用适合的部分，无需更换组件库。

| 项目取舍 | 优先查阅 |
| --- | --- |
| 在 Apple 设备上随分屏、字号与安全区调整布局 | [Apple HIG](#apple-hig) |
| 窗口变宽后，单栏切换到多栏并保留当前任务 | [Google Material Design 3](#google-material-design-3) |
| 桌面工具中协调命令栏、图标、正文与浮层 | [Microsoft Fluent 2](#microsoft-fluent-2) |
| 高密度表格、分析视图与图表共用对齐线 | [IBM Carbon](#ibm-carbon) |
| 协作工作区在导航、面板与正文之间分配宽度 | [Atlassian Design System](#atlassian-design-system) |
| Web 表单、筛选栏和表格复用现有 Ant 组件 | [Ant Design](#ant-design) |

下文摘取官方规则与默认值，选型提示和「项目验收」为应用建议。字号与行高按「字号/行高」表示。原生平台的 pt、dp、sp 保留原单位。Web 先看现有 CSS 和组件库的实现，按实际可用空间定值。列数、断点和变量名按所装版本及主题核对。跨体系借用布局思路时，把它映射到本项目的变量，避免同一用途并存两套刻度。

写入 [DESIGN.md](design-parameters.md#项目规范-designmd) 时只保留采用的规则。例如项目用 Material 的单栏与多栏切换思路，实际由侧栏展开后的可用宽度决定重排，就应写明触发重排的容器和实测临界宽度，分别注明官方原则与项目取值。

## Apple HIG

- **布局与对齐**　iOS 和 iPadOS 分别判断水平和垂直空间的 compact / regular。分屏、窗口缩放都可能改变可用空间。以安全区、布局边距和可读内容区域组织内容，标题、列表和正文沿对应的起始边对齐。背景可铺至边缘，主要内容和操作避开遮挡。按系统布局指引取边距，不给全部机型指定一套列数和像素断点。[布局](https://developer.apple.com/design/human-interface-guidelines/layout) · [方向性边距](https://developer.apple.com/documentation/uikit/uiview/directionallayoutmargins)
- **留白与命中**　iOS、iPadOS 的默认控件尺寸为 44×44 pt，辅助功能表中的最小控件尺寸为 28×28 pt。按钮通常要提供至少 44×44 pt 的命中区。带可见外框和无框控件四周的留白可分别参考约 12 和 24 pt，按相邻操作误触风险调整。不要把控件尺寸、图标大小、命中区、页面栅格混为一谈。[控件尺寸与间隔](https://developer.apple.com/design/human-interface-guidelines/accessibility) · [按钮](https://developer.apple.com/design/human-interface-guidelines/buttons)
- **视觉层级**　默认文字大小在 iOS、iPadOS 为 17 pt，在 macOS 为 13 pt。用系统文字样式表达主次，支持动态字体和换行。用语义色响应外观和对比度变化，突出最可能的动作。Liquid Glass 主要用于导航与控件层，正文保持可读，避免层层叠加半透明背景。[排版](https://developer.apple.com/design/human-interface-guidelines/typography) · [颜色](https://developer.apple.com/design/human-interface-guidelines/color) · [材质](https://developer.apple.com/design/human-interface-guidelines/materials)

**项目验收**　放大文字，分别看窄窗和刚出现双栏的宽度。若列表随字号变宽，检查详情中的长名称和金额末位，必要时限制列表占比或按栏宽重排。滚到末项，检查底栏遮挡和相邻小图标的命中范围。网页模拟不能证明原生安全区或动态字体表现。

## Google Material Design 3

- **栅格与断点**　先给系统栏和导航留位，再放主内容与辅助栏。标题、主内容和次要操作各沿稳定的对齐线排列。窗口宽度按 dp 划分，compact 小于 600，medium 从 600 起，expanded 从 840 起，large 从 1200 起，extra-large 从 1600 起。紧凑时用单栏，变宽后按内容决定是否并排。底部导航可换成侧栏，保留同一目的地。[栅格与对齐线](https://m3.material.io/foundations/layout/grids-spacing/grids) · [断点](https://m3.material.io/foundations/layout/breakpoints/overview)
- **间距**　[紧凑布局](https://m3.material.io/foundations/layout/breakpoints/compact)两侧各留 16dp。[中等](https://m3.material.io/foundations/layout/breakpoints/medium)、[展开](https://m3.material.io/foundations/layout/breakpoints/expanded)和[大窗口](https://m3.material.io/foundations/layout/breakpoints/large-extra-large)的边距及栏间距参考 24dp。间距以 8dp 为基准，内部有 2、4、6、10dp 等细分值。区分外边距、内边距和相邻元素间隔。官方 [spacing tokens](https://m3.material.io/styles/spacing/tokens) 的 `space100` 是 8dp，在 Web 中映射到本地变量。Android 可交互目标至少 48×48dp。[触控](https://developer.android.com/develop/ui/compose/accessibility/api-defaults)
- **视觉层级**　按 Display、Headline、Title、Body、Label 选用需要的层级。Android 默认 Body Large 为 16/24sp，Body Medium 为 14/20sp。前景按角色配对，如 `primary` 配 `onPrimary`，容器配对应的内容色。相邻表面先用色调分层，必要时再加阴影。海拔级别 0–5 对应 0、1、3、6、8、12dp，不能直接用作 CSS 模糊半径。[字级](https://m3.material.io/styles/typography/type-scale-tokens) · [字号源码](https://github.com/androidx/androidx/blob/androidx-main/compose/material3/material3/src/commonMain/kotlin/androidx/compose/material3/tokens/TypeScaleTokens.kt) · [颜色角色](https://m3.material.io/styles/color/roles) · [海拔](https://m3.material.io/styles/elevation/overview) · [级别源码](https://github.com/androidx/androidx/blob/androidx-main/compose/material3/material3/src/commonMain/kotlin/androidx/compose/material3/tokens/ElevationTokens.kt)

**项目验收**　带着筛选和未提交输入跨过分栏边界，检查当前记录、草稿和返回位置。再让一条记录移出筛选，区分暂留的操作结果与返回后的列表选择。再次展开时，详情应与有效选择或空态一致。

## Microsoft Fluent 2

- **栅格与留白**　栏网格组织横向分区，需要行列同时对齐时用模块网格。宽度分级从 320、480、640、1024、1366、1920px 起。用 4px 节奏组织布局，常用间距为 4、8、12、16、20、24、32px。图标边界自带留白时，可用 2、6、10px 微调。图标居中于各自槽位，相邻文字沿统一起始边排列。组内紧凑，组间加大间隔。[布局、间距与断点](https://fluent2.microsoft.design/layout)
- **字级与颜色**　Web 的 Caption 1 为 12/16px，Body 1 为 14/20px，Subtitle 2 为 16/22px，Title 3 为 24/32px。用中性色承载大面积表面和正文，品牌色引导重点，状态色表达含义。组件优先用表达用途的别名变量，跟随明暗和高对比主题。[字级](https://fluent2.microsoft.design/typography) · [颜色](https://fluent2.microsoft.design/color) · [变量](https://fluent2.microsoft.design/design-tokens)
- **组件与层级**　同一组操作突出一个最重要的按钮，等权时降低强调。阴影由轮廓和环境两部分组成，级别有 2、4、8、16、28、64。例如浅色无边框卡片可用 Shadow 4，弹出对话框用 Shadow 64。沿用整组主题值。[按钮](https://fluent2.microsoft.design/components/web/react/core/button/usage) · [阴影](https://fluent2.microsoft.design/elevation)

**项目验收**　用键盘聚焦一个将被折叠的命令，缩窄后从更多菜单继续，展开后查焦点去向。切换主题，分别打开菜单和对话框。确认菜单没有意外遮盖整页，对话框遮罩只覆盖预期区域，关闭后焦点可继续操作。

## IBM Carbon

- **栅格与留白**　2x Grid 的基本单元为 8px。标准断点 320、672、1056、1312、1584px 分别为 4、8、16、16、16 列。列内侧留白基准为 16px，对应外边距分别为 0、16、16、16、24px。让标题、图表和表格内容沿网格关键线对齐。随宽度放大同一张图可用流式列，需要展示更多同尺寸对象时可用固定单元换行。[2x Grid](https://carbondesignsystem.com/elements/2x-grid/overview/)
- **间距与密度**　`$spacing-01` 到 `$spacing-07` 依次为 2、4、8、12、16、24、32px。表头和数据行可用 24、32、40、48、64px，常规默认 40px，多行内容可用 64px。按信息量选密度，表头与数据行按同档对齐。[间距](https://carbondesignsystem.com/elements/spacing/overview/) · [表格尺寸](https://carbondesignsystem.com/components/data-table/usage/)
- **视觉层级**　产品界面以 14px 为基础，使用固定标题层级。内容展示以 16px 为基础，可用流式大标题。表头和单元格可同为 14px，靠 600 与 400 字重区分。容器从背景逐层使用 `$layer-01` 到 `$layer-03`，字段、边框和悬停色随所在层配套。[字级](https://carbondesignsystem.com/elements/typography/type-sets/) · [表格样式](https://carbondesignsystem.com/components/data-table/style/) · [分层](https://carbondesignsystem.com/elements/color/usage/) · [颜色变量](https://carbondesignsystem.com/elements/color/tokens/)

**项目验收**　带复选框和排序按钮切换密度，分别量表头与数据行。排序后核对勾选记录、金额合计和列对齐。横滚到末列时检查行标识仍可辨认、数值与单位对应，页面本身没有跟着溢出。

## Atlassian Design System

- **栅格与对齐**　视口断点为 xxs 320、xs 480、s 768、m 1024、l 1440、xl 1768px。主内容区在 xxs 为 2 列，xs 和 s 为 6 列，m 起为 12 列。前两种列数用 12px 栏距与 16px 页边距，12 列用 16px 栏距与 32px 页边距。固定宽版上限 1296px，长文窄版上限 864px，均含边距。外层内容容器对齐栅格，内部按钮、表格列等用间距变量安排。[栅格](https://atlassian.design/foundations/grid/)
- **间距与字级**　以 8px 为基准。按默认根字号，`space.050`、`space.100`、`space.150`、`space.200`、`space.300`、`space.400` 分别为 4、8、12、16、24、32px。`font.body.small` 为 12/16px，`font.body` 为 14/20px，`font.heading.medium` 为 20/24px。实现沿用 rem 变量。[间距](https://atlassian.design/foundations/spacing/) · [字级](https://atlassian.design/foundations/typography/)
- **颜色与层级**　颜色按属性、角色、强调程度和交互态选取，如 `color.background.danger.bold.hovered`。普通表面承载主体，内凹区域仅放在普通表面上。抬升内容与浮层分别配套使用 `elevation.surface.raised` 和 `elevation.shadow.raised`、`elevation.surface.overlay` 和 `elevation.shadow.overlay`。[颜色](https://atlassian.design/foundations/color/) · [层级](https://atlassian.design/foundations/elevation/)

**项目验收**　保持窗口宽度不变，收放导航与批注面板。分别检查视口栅格、正文可用宽度和内部字段重排。输入批注后换记录再返回，核对草稿归属、抽屉焦点以及暗色下的浮层边界。

## Ant Design

- **栅格与留白**　Web 的 Row 和 Col 共用 24 栅格，栏距推荐从 16px 起按 8px 递增，可分别设置水平与垂直间距。默认 xs 小于 576px，sm、md、lg、xl、xxl 依次从 576、768、992、1200、1600px 起。6.3.0 起增加 xxxl 1920px。使用前检查主题断点覆盖。[响应式栅格](https://ant.design/components/grid-cn/)
- **对齐与尺寸**　标题和正文共用左边线。横排表单可按标签末端对齐，数值列统一精度并右对齐。默认主题的 `marginXS/SM/MD/LG/XL` 分别为 8、12、20、24、32px，`margin` 为 16px。`controlHeightSM`、`controlHeight`、`controlHeightLG` 分别为 24、32、40px，基础 `borderRadius` 为 6px。[对齐](https://ant.design/docs/spec/alignment-cn/) · [主题变量](https://ant.design/docs/react/customize-theme-cn/)
- **视觉层级**　默认 `fontSize` 为 14px，配套行高约 22px。主操作、正文和次要说明分别取主题中的 `colorPrimary`、`colorText`、`colorTextSecondary`。常驻无边框卡片、下拉菜单、对话框分别参考 `boxShadowTertiary`、`boxShadowSecondary`、`boxShadow`。React 项目用 ConfigProvider 的主题配置管理共用值，单个组件特例优先检查 Component Token。[字阶](https://ant.design/docs/spec/font-cn/) · [阴影](https://ant.design/docs/spec/shadow-cn/) · [主题配置](https://ant.design/docs/react/customize-theme-cn/)

**项目验收**　触发多行错误，再把表单从多列缩到单列。检查错误提示与本项控件的距离小于它与下一标签的距离，辅助技术能按字段找到提示。换主题后展开下拉菜单，核对浮层的背景和文字。更正后检查错误消失、输入保留。
