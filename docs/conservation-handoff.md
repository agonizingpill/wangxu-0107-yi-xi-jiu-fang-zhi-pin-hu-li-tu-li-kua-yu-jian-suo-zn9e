# 现场工作入口

CLI 和 HTTP 接受相同命令体。实物操作先执行 `intake.open`、`intake.layer` 和 `intake.care_state`。状态为 review、active、quarantine。附加材料会把在用标签退回复核，混合材料必须有两种独立的层。修订类请求带上查询所得的 `expected_revision`。

`care.restrict` 接受禁用或需现场见证。需见证的限制可用 `care.witness` 提供当前版本的支持或拒绝收据。退役用 `care.remove`。动作可以是 air、brush、solvent、rinse、press，或条件覆盖全部动作。

`lookup.search` 请求带 lookup、accession、query、source_language 和 target_language。相近词条无法自动确定时，操作员通过 `lookup.choose` 确认本次查询确实命中的词。查具体出处用 `lookup.quote`。签发使用 `packet.issue` 并带修护桌目的。已签出包固定选择，检查可用 `packet.view`、`packet.verify`、`packet.summary`。

破标签分片抄录先以 `label.plan` 登记 label、accession、目标语和固定片号，之后用 `label.transcribe` 逐片投稿；迟到或补录的片按片号与 version 认版本，旧 version 不能覆盖新版。片号未收齐前 `label.lookup` 只回 `pending`，收齐后逐片找核准词，只有各片都命中的译文恰好一条才回 `recommended`；没有交集或有多条交集时回 `manual_review`，交修护员核对。抄录更正会撤回旧结论，重算须带 `expected_revision`；词条新版发布或物理状态变化使旧结论变为 `stale`。查片失败可重试，未完整前只报待核。`label.result` 读取既有结论，`label.view` 查看片号收齐状态。

查阅员只能读取公开译文与当前状态。管理员可核对原样盒编号与见证收据。物件和译文资料的改动使历史包状态变为 stale，并停止返回旧词语内容。
