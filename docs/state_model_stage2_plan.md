# 状态模型阶段②设计稿：单一权威模型

> 状态：**计划**（未实施）。本文档是 2026-12-02 依实测写的迁移设计；每一步都要求
> "先测量 → 修改 → 证明（旧代码失败/新代码通过）→ 全量门禁 → 独立提交"。
> 前置已完成的阶段①（删 102 条死投影、paleoisochron 派生量不再持久化）与
> 阶段③第一步（141 条单字段 action 收进 `_SIMPLE_SETTERS` 声明表）是本设计的基础。

## 〇、结论先行

权威模型**已经是** `StateStore._snapshot`（事务、回滚、`_warn_direct_mutations` 都以它为准）。
阶段②不是"换权威"，而是**消灭权威的影子副本**：每个字段现在同时存在于
`store._snapshot`、`AppState` 的持有者属性（如 `state.overlay.show_model_curves`）、
`snapshot()` 投影副本、持久化载荷四处；其中**持有者属性是纯派生缓存**（只被
`sync_state_store_to_app` 写入、被 getter 读取），却承担着 getter 的事实数据源角色。
目标：getter 直读权威，持有者只保留"store 尚未挂载前的引导"这一职责。

## 一、现状图（实测）

### 1.1 写路径（现在的样子）

```
UI 调用
  │
  ├─ state_gateway.set_x(...)            192 个显式 setter（169 个是单行 _dispatch 委托）
  │     └─ store.dispatch(action)         事务：浅拷贝 before → dispatch_action → _sync_state → 失败回滚
  │           ├─ _SIMPLE_SETTERS 表        141 个 action（表达式逐字保留）
  │           ├─ 剩余 39 分支链            33 个多语句 + 5 个读快照兜底 + 链头
  │           └─ sync_state_store_to_app   ~41 条写回：29 拷贝/强转 + 7 豁免运行时事实 + 5 _payload_copy
  │
  └─ app_state.x = ...                    属性 setter → dispatch_or_apply（store 已挂载 ⇒ 走 dispatch）
        getter 读 self.overlay.x          ⚠ 持有者属性 = 快照的派生缓存，却是 getter 的事实数据源
```

### 1.2 一个字段的登记点清单（新增一个字段仍要碰 7 处）

| 登记点 | 现状 | 阶段②/③ 处置 |
|---|---|---|
| `core/state/fields.py`（FieldSpec） | ✅ 已是权威：166 字段，default/normalize/copy/holder/project/restore | **扩展**：加 `action`/`payload_key`/`view` 维度 |
| `_dispatch_handlers.py` | 141 条已收进声明表，但**逐字手写** | 阶段②A：由注册表生成（69 条已与注册表同名强转） |
| `gateway.py` 192 个 setter | 169 个单行委托**保持显式**（本会话判定：换魔法 `__getattr__` 是倒退 ✗） | 阶段②C：**完备性验证测试**（动作名 ↔ setter 名逐一对照），暂不生成 |
| `_normalizers.sync_state_store_to_app` | ~41 条手写写回 | 阶段②B：按 FieldSpec 的 holder/copy 维度生成；等价性用现有扰动守卫 + 新 golden 断言 |
| `persistence/schema.py` 白名单 | 手写 frozenset，但**自带自检**（overlap/missing/dead_exclusions） | 阶段②D：由 `persist` 维度派生，自检改为生成端断言 |
| `app_state.py` 55 对 property | getter 读持有者 ✗ | 阶段②E：getter 直读快照（分片迁移） |
| `_panel_style_handlers.py`（163 行） | 字段名 → gateway setter 手工映射 | 阶段②C 附带：同一完备性测试覆盖 |

### 1.3 权威的既有保障（阶段②要保住的东西）

- 事务与回滚：`dispatch()` 浅拷贝 `before` + 异常回滚；选择分支已改为重绑定使回滚真实生效（`928eebc`）。
- 别名防护：`_payload_copy` 在 sync 与投影两边界拷贝（`b6afd7b`、`c6d1af4`）；测试 `test_payload_aliasing` / `test_sync_aliasing` 已把"外部修改不得穿透"钉死。
- 直接修改守卫：`_warn_direct_mutations` 每次 dispatch 前比对快照与 live（豁免 11 个运行时事实字段）。
- golden 往返网：保存→改值→加载→206 键逐键比较（`test_session_round_trip_golden`）。

## 二、目标形态

1. **一个字段，一处声明**：`fields.py` 的 FieldSpec 扩展出 `action`（动作名）、
   `payload_key`、`payload_coerce`（动作载荷强转）、`persist: "session"|"ui"|None`、
   `read_via`（getter 读法）。其余登记点全部**由注册表派生或被完备性测试钉死**。
2. **getter 直读权威**：AppState property getter 在 store 已挂载时读
   `store.snapshot_value(name)`（O(1) dict 访问）；持有者属性仅在 store 未挂载的引导期有值。
3. **写路径不变**：所有写入仍走 dispatch 事务（这是本会话修过的正确核心，不动）。

## 三、迁移步骤（每步：内容 / 证明 / 守卫 / 回滚）

### 步骤 A：`_SIMPLE_SETTERS` 由注册表生成（最安全，先做）

- **内容**：给 FieldSpec 加 `action`/`payload_key`/`payload_coerce`；69 条共享强转的
  条目由 `fields.simple_setters()` 生成；其余 72 条留在手写表中，两表合并。
- **证明**：新测试断言"生成表 ∪ 手写表 == 今日提交的 141 条表"（逐条 action→(field,coerce)
  相等）。等价性由**差集必须为空**保证；将来任何人改了注册表或手写表而不一致，此测试红。
- **守卫**：现有 `test_dispatch_simple_setters`（含 69 条共享强转计数钉死）全部保持绿；
  全量门禁 + golden 往返。
- **回滚**：单文件还原即可（生成函数与表在同一提交，revert 即回到手写）。

### 步骤 B：sync 写回由注册表生成

- **内容**：FieldSpec 的 `holder`（如 `"overlay"`）与 `copy` 已经存在；把
  `sync_state_store_to_app` 的 ~41 条写回改为按 FieldSpec 循环生成，豁免名单
  （`_DIFF_WARN_EXCLUDED` 的 11 个运行时事实）保留显式。
- **证明**：生成前后对每个字段做行为等价——现有 `check_state_sync_coverage.py`
  （扰动 174 字段无缺口）+ 新测试"逐字段：dispatch 后 `getattr(app_state, holder.name) ==
  snapshot[name]` 且对象身份不同（拷贝语义）"。
- **守卫**：扰动守卫 + 别名测试（`test_payload_aliasing`/`test_sync_aliasing`）+ 全量门禁。
- **回滚**：sync 函数单文件还原。

### 步骤 C：完备性验证（不生成，只钉死）

- **内容**：新守卫 `check_state_declaration_coverage.py`：断言
  ① `SET_X` 动作 ↔ `gateway.set_x` setter 一一对应（192 个全查）；
  ② `_panel_style_handlers` 的每个键都指向存在的 setter；
  ③ 每个带 `action` 维度的 FieldSpec 的动作名都真实存在。
- **理由**：169 个单行 setter 保持显式可读可跳转（IDE/守卫双确认）；生成代码会让
  `check_gateway_*` 四个守卫与 IDE 失去目标。**完备性测试给出同等的"漏登记必红"**。
- **守卫**：新守卫进入 `scripts/check_*.py` 家族，接入全量门禁。

### 步骤 D：持久化白名单由注册表派生

- **内容**：FieldSpec 加 `persist` 维度；`SESSION_FIELDS`/`UI_STATE_FIELDS` 改为
  按维度过滤生成；schema.py 现有的 overlap/missing/dead 三项自检保留并断言生成结果。
- **证明**：golden 往返测试不改一行仍绿 = 保存/加载行为逐键等价。
- **风险**：旧会话文件里有而新白名单没有的键 → `restore_snapshot` 的 skipped 警告路径
  必须仍工作（它按 `_META_KEYS`/`_DERIVED_KEYS` 静默忽略 ✓ 已有测试）。

### 步骤 E：getter 直读权威（最大、最后、分片）

- **前置审计（步骤 E0）**：全仓扫描绕过网关写 `app_state.*` / `state.overlay.*` 的代码。
  `_warn_direct_mutations` 的告警记录是线索；任何未走 dispatch 的写入点必须先改为走
  dispatch（它们现在是"被警告然后被下次 sync 回滚"——getter 直读后它们会**永久丢失**，
  这是本步骤唯一真正的行为变化，必须清零后才能进行）。
- **内容**：分片迁移：每批 5–10 个 property，getter 改为 store 直读；持有者仅保留
  引导期语义。每批独立提交。
- **证明**：每批：dispatch 一个动作 → getter 立即反映（不等 sync 之外的任何东西）；
  `check_state_sync_coverage` 扰动守卫保持绿。
- **风险与缓解**：渲染热路径读 app_state 的次数多——快照 dict 访问 O(1)，无回归风险；
  真正的风险是 E0 漏掉一个直写点 → 用守卫把"直写点=0"钉死后再动 getter。

## 四、风险清单

| 风险 | 缓解 |
|---|---|
| E0 直写点漏网 → 用户操作在 getter 直读后丢失 | 步骤顺序：先清零直写点并加守卫，再动 getter；分片每批全量门禁 |
| 生成表与手写表漂移 | 步骤 A/B 的差集必须为空测试；任何人单边修改即红 |
| 持有者在引导期（store 未挂载）语义 | `dispatch_or_apply` 的 apply 回退路径保留；getter 在 store 为 None 时读持有者 |
| 运行时事实字段（11 个豁免）被误生成 | 豁免名单保持显式，生成器跳过它们并有测试钉住名单 |
| 性能 | getter 直读 = dict O(1)；sync 生成化不增加每次 dispatch 的工作量 |

## 五、明确不做的事

1. **不为 169 个单行 setter 生成代码**：显式 > 魔法（`__getattr__` 让四个网关守卫与 IDE
   失明）；用完备性测试达到同一保障。
2. **不改写路径**：dispatch 事务 + 回滚 + 别名拷贝是本会话用血换来的正确核心，保持。
3. **不删 `_DIFF_WARN_EXCLUDED`**：11 个运行时事实字段（matplotlib 对象、df_global 等）
   按健康检查记录"有意不持久化"，继续豁免。

## 六、验收口径

- 每步独立提交、全量门禁绿（pytest + 15 守卫 + 两个 locale 检查）+ golden 往返绿。
- 全部完成后："新增一个字段只改 `fields.py` 一处 + 一个 gateway setter（保持显式）"，
  其余登记点由生成或守卫兜底——用一次真实的新增字段演练来验收。
