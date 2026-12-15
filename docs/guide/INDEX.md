# ۷. نمایهٔ مسیرها و نمادها

[فهرست](README.md) · تولید با python3 docs/guide/index.py

شماره‌ها خط تعریف در نسخهٔ نمایه هستند. برای کاهش مصرف، نام تابع یا تست را با grep بیابید. فایل‌های خود دفترچه در فهرست اصلی‌اند.

## root

### [.gitignore](../../.gitignore)

### [AGENTS.md](../../AGENTS.md)

### [CHANGELOG.md](../../CHANGELOG.md)

### [LAB_VERSION](../../LAB_VERSION)

### [README.md](../../README.md)

### [TwoSides.html](../../TwoSides.html)

- [`sim`](../../TwoSides.html#L10) · 10
- [`stop`](../../TwoSides.html#L42) · 42
- [`draw`](../../TwoSides.html#L43) · 43
- [`move`](../../TwoSides.html#L59) · 59

### [VERSION](../../VERSION)

### [agent.md](../../agent.md)

### [server.py](../../server.py)

- [`PAGE`](../../server.py#L6) · 6
- [`Handler`](../../server.py#L9) · 9
- [`Handler.do_GET`](../../server.py#L10) · 10
- [`Handler.do_HEAD`](../../server.py#L13) · 13
- [`Handler.respond`](../../server.py#L16) · 16

## lab

### [lab/ACCOUNT_DASHBOARD_VERSION](../../lab/ACCOUNT_DASHBOARD_VERSION)

### [lab/__init__.py](../../lab/__init__.py)

### [lab/account_dashboard.py](../../lab/account_dashboard.py)

- [`PREFIX`](../../lab/account_dashboard.py#L21) · 21
- [`VERSION`](../../lab/account_dashboard.py#L22) · 22
- [`POLL_SECONDS`](../../lab/account_dashboard.py#L23) · 23
- [`FRESH_SECONDS`](../../lab/account_dashboard.py#L24) · 24
- [`Accounts`](../../lab/account_dashboard.py#L27) · 27
- [`Accounts.__init__`](../../lab/account_dashboard.py#L28) · 28
- [`Accounts.register`](../../lab/account_dashboard.py#L45) · 45
- [`Accounts.public`](../../lab/account_dashboard.py#L59) · 59
- [`Accounts.poll`](../../lab/account_dashboard.py#L71) · 71
- [`Accounts._poll_one`](../../lab/account_dashboard.py#L82) · 82
- [`SnapshotReader`](../../lab/account_dashboard.py#L105) · 105
- [`SnapshotReader.__init__`](../../lab/account_dashboard.py#L106) · 106
- [`SnapshotReader.__call__`](../../lab/account_dashboard.py#L121) · 121
- [`create`](../../lab/account_dashboard.py#L128) · 128
- [`main`](../../lab/account_dashboard.py#L184) · 184

### [lab/app.py](../../lab/app.py)

- [`PREFIX`](../../lab/app.py#L9) · 9
- [`ORIGIN`](../../lab/app.py#L10) · 10
- [`read_secret`](../../lab/app.py#L13) · 13
- [`create`](../../lab/app.py#L29) · 29
- [`run`](../../lab/app.py#L230) · 230
- [`main`](../../lab/app.py#L263) · 263

### [lab/bind_demo.py](../../lab/bind_demo.py)

- [`verify`](../../lab/bind_demo.py#L4) · 4
- [`run`](../../lab/bind_demo.py#L13) · 13

### [lab/broker.py](../../lab/broker.py)

- [`call`](../../lab/broker.py#L12) · 12
- [`ProbeFailure`](../../lab/broker.py#L46) · 46
- [`run_snapshot`](../../lab/broker.py#L50) · 50
- [`probe_error`](../../lab/broker.py#L117) · 117
- [`Direct`](../../lab/broker.py#L132) · 132
- [`Direct.__init__`](../../lab/broker.py#L135) · 135
- [`Direct.check`](../../lab/broker.py#L141) · 141
- [`Direct.amount_fields`](../../lab/broker.py#L165) · 165
- [`Direct.start`](../../lab/broker.py#L168) · 168
- [`Direct.settle`](../../lab/broker.py#L209) · 209
- [`Direct.request`](../../lab/broker.py#L212) · 212
- [`Direct.order`](../../lab/broker.py#L216) · 216
- [`Direct.intent`](../../lab/broker.py#L232) · 232
- [`Direct.enter`](../../lab/broker.py#L257) · 257
- [`Direct.monitor`](../../lab/broker.py#L293) · 293
- [`Direct.step`](../../lab/broker.py#L398) · 398

### [lab/chain.py](../../lab/chain.py)

- [`transport`](../../lab/chain.py#L14) · 14
- [`Chain`](../../lab/chain.py#L43) · 43
- [`Chain.__init__`](../../lab/chain.py#L47) · 47
- [`Chain.register`](../../lab/chain.py#L54) · 54
- [`Chain.registered_accounts`](../../lab/chain.py#L88) · 88
- [`Chain.select_account`](../../lab/chain.py#L93) · 93
- [`Chain.test_account_connection`](../../lab/chain.py#L104) · 104
- [`Chain.bind`](../../lab/chain.py#L111) · 111
- [`Chain.running_trial`](../../lab/chain.py#L130) · 130
- [`Chain.request`](../../lab/chain.py#L134) · 134
- [`Chain.unresolved_debit`](../../lab/chain.py#L141) · 141
- [`Chain.record_unresolved_debit`](../../lab/chain.py#L164) · 164
- [`Chain.reconcile`](../../lab/chain.py#L180) · 180
- [`Chain.reset_phase`](../../lab/chain.py#L259) · 259
- [`Chain.start_fresh_after_review`](../../lab/chain.py#L286) · 286
- [`Chain.resume_reconciled`](../../lab/chain.py#L289) · 289
- [`Chain.halt`](../../lab/chain.py#L319) · 319
- [`Chain.market`](../../lab/chain.py#L334) · 334
- [`Chain.check_margin`](../../lab/chain.py#L339) · 339
- [`Chain.start_auto`](../../lab/chain.py#L399) · 399
- [`Chain.public`](../../lab/chain.py#L419) · 419
- [`Chain.step`](../../lab/chain.py#L465) · 465
- [`Chain.start`](../../lab/chain.py#L511) · 511

### [lab/defer_update.py](../../lab/defer_update.py)

- [`defer`](../../lab/defer_update.py#L8) · 8

### [lab/demo_permissions.py](../../lab/demo_permissions.py)

- [`WORKER`](../../lab/demo_permissions.py#L12) · 12
- [`xfocus`](../../lab/demo_permissions.py#L149) · 149
- [`prepare_terminal`](../../lab/demo_permissions.py#L192) · 192

### [lab/direct.py](../../lab/direct.py)

### [lab/engine.py](../../lab/engine.py)

- [`ROLES`](../../lab/engine.py#L12) · 12
- [`OPPOSITE`](../../lab/engine.py#L13) · 13
- [`ACTIVE`](../../lab/engine.py#L14) · 14
- [`require`](../../lab/engine.py#L17) · 17
- [`Paper`](../../lab/engine.py#L22) · 22
- [`Paper.fill`](../../lab/engine.py#L23) · 23
- [`initial`](../../lab/engine.py#L32) · 32
- [`Lab`](../../lab/engine.py#L49) · 49
- [`Lab.__init__`](../../lab/engine.py#L50) · 50
- [`Lab.load`](../../lab/engine.py#L70) · 70
- [`Lab.save`](../../lab/engine.py#L78) · 78
- [`Lab.halt`](../../lab/engine.py#L87) · 87
- [`Lab.public`](../../lab/engine.py#L91) · 91
- [`Lab.register`](../../lab/engine.py#L104) · 104
- [`Lab.check`](../../lab/engine.py#L129) · 129
- [`Lab.test`](../../lab/engine.py#L147) · 147
- [`Lab.refresh`](../../lab/engine.py#L157) · 157
- [`Lab.amount_fields`](../../lab/engine.py#L164) · 164
- [`Lab.start`](../../lab/engine.py#L167) · 167
- [`Lab.stop`](../../lab/engine.py#L203) · 203
- [`Lab.step`](../../lab/engine.py#L214) · 214
- [`Lab.settle`](../../lab/engine.py#L287) · 287
- [`Lab.next_day`](../../lab/engine.py#L325) · 325

### [lab/feeds.py](../../lab/feeds.py)

- [`HPR_SHA`](../../lab/feeds.py#L10) · 10
- [`chart`](../../lab/feeds.py#L13) · 13
- [`signal`](../../lab/feeds.py#L35) · 35
- [`read_account`](../../lab/feeds.py#L64) · 64
- [`validated`](../../lab/feeds.py#L91) · 91

### [lab/immediate.py](../../lab/immediate.py)

- [`FeedPending`](../../lab/immediate.py#L14) · 14
- [`parse`](../../lab/immediate.py#L18) · 18
- [`build`](../../lab/immediate.py#L37) · 37
- [`chart`](../../lab/immediate.py#L66) · 66

### [lab/manual.py](../../lab/manual.py)

- [`demo_call`](../../lab/manual.py#L15) · 15
- [`Manual`](../../lab/manual.py#L26) · 26
- [`Manual.__init__`](../../lab/manual.py#L29) · 29
- [`Manual.locked`](../../lab/manual.py#L40) · 40
- [`Manual.toggle`](../../lab/manual.py#L43) · 43
- [`Manual.identity`](../../lab/manual.py#L48) · 48
- [`Manual.submit`](../../lab/manual.py#L54) · 54
- [`Manual.reconcile`](../../lab/manual.py#L76) · 76
- [`Manual.close_pair`](../../lab/manual.py#L106) · 106
- [`Manual.persist`](../../lab/manual.py#L114) · 114
- [`Manual.invoke`](../../lab/manual.py#L123) · 123
- [`Manual.enter_trial`](../../lab/manual.py#L148) · 148
- [`Manual.follow`](../../lab/manual.py#L186) · 186
- [`Manual.step`](../../lab/manual.py#L215) · 215

### [lab/monitor.py](../../lab/monitor.py)

- [`later`](../../lab/monitor.py#L13) · 13
- [`Monitor`](../../lab/monitor.py#L22) · 22
- [`Monitor.__init__`](../../lab/monitor.py#L28) · 28
- [`Monitor.enabled`](../../lab/monitor.py#L36) · 36
- [`Monitor.public`](../../lab/monitor.py#L41) · 41
- [`Monitor.toggle`](../../lab/monitor.py#L48) · 48
- [`Monitor.register`](../../lab/monitor.py#L66) · 66
- [`Monitor.queue`](../../lab/monitor.py#L71) · 71
- [`Monitor.current_generation`](../../lab/monitor.py#L76) · 76
- [`Monitor.slot`](../../lab/monitor.py#L80) · 80
- [`Monitor.step`](../../lab/monitor.py#L83) · 83
- [`Monitor._poll`](../../lab/monitor.py#L103) · 103

### [lab/mt5_worker.py](../../lab/mt5_worker.py)

- [`MAGIC`](../../lab/mt5_worker.py#L9) · 9
- [`check`](../../lab/mt5_worker.py#L12) · 12
- [`account`](../../lab/mt5_worker.py#L17) · 17
- [`empty`](../../lab/mt5_worker.py#L35) · 35
- [`price_for_cash`](../../lab/mt5_worker.py#L39) · 39
- [`quote`](../../lab/mt5_worker.py#L62) · 62
- [`prepare`](../../lab/mt5_worker.py#L92) · 92
- [`position`](../../lab/mt5_worker.py#L167) · 167
- [`status`](../../lab/mt5_worker.py#L190) · 190
- [`inspect_demo`](../../lab/mt5_worker.py#L245) · 245
- [`recover_demo`](../../lab/mt5_worker.py#L255) · 255
- [`confirm_demo`](../../lab/mt5_worker.py#L295) · 295
- [`execute`](../../lab/mt5_worker.py#L375) · 375
- [`run`](../../lab/mt5_worker.py#L509) · 509

### [lab/phase_policy.py](../../lab/phase_policy.py)

- [`PROP_VOLUME`](../../lab/phase_policy.py#L4) · 4
- [`PERSONAL_RATIO`](../../lab/phase_policy.py#L5) · 5
- [`STOP_DISTANCE`](../../lab/phase_policy.py#L6) · 6
- [`TARGET_PERCENT`](../../lab/phase_policy.py#L7) · 7
- [`PREVIOUS_COST`](../../lab/phase_policy.py#L8) · 8
- [`PAYOUT_PERCENT`](../../lab/phase_policy.py#L9) · 9
- [`DEVIATION`](../../lab/phase_policy.py#L10) · 10
- [`PERSONAL_GUARD_MARGIN`](../../lab/phase_policy.py#L11) · 11
- [`risk_settings`](../../lab/phase_policy.py#L14) · 14
- [`settings`](../../lab/phase_policy.py#L33) · 33

### [lab/probe.py](../../lab/probe.py)

- [`observe`](../../lab/probe.py#L12) · 12
- [`terminal_count`](../../lab/probe.py#L26) · 26
- [`Probe`](../../lab/probe.py#L42) · 42
- [`Probe.__init__`](../../lab/probe.py#L45) · 45
- [`Probe.public`](../../lab/probe.py#L52) · 52
- [`Probe.register`](../../lab/probe.py#L58) · 58
- [`Probe.queue`](../../lab/probe.py#L64) · 64
- [`Probe._finish`](../../lab/probe.py#L89) · 89
- [`Probe.start`](../../lab/probe.py#L110) · 110
- [`Probe.step`](../../lab/probe.py#L113) · 113

### [lab/reader.py](../../lab/reader.py)

- [`inspect`](../../lab/reader.py#L7) · 7

### [lab/requirements.txt](../../lab/requirements.txt)

### [lab/snapshot.py](../../lab/snapshot.py)

- [`snapshot`](../../lab/snapshot.py#L7) · 7

### [lab/templates/account_dashboard.html](../../lab/templates/account_dashboard.html)

### [lab/templates/account_dashboard.js](../../lab/templates/account_dashboard.js)

### [lab/templates/chain.html](../../lab/templates/chain.html)

### [lab/templates/dashboard.html](../../lab/templates/dashboard.html)

### [lab/templates/denied.html](../../lab/templates/denied.html)

### [lab/templates/index.html](../../lab/templates/index.html)

### [lab/templates/manual.html](../../lab/templates/manual.html)

### [lab/version.py](../../lab/version.py)

- [`VERSION`](../../lab/version.py#L2) · 2

## scripts

### [scripts/add-login-user.py](../../scripts/add-login-user.py)

- [`config`](../../scripts/add-login-user.py#L15) · 15
- [`request`](../../scripts/add-login-user.py#L19) · 19
- [`grant_all`](../../scripts/add-login-user.py#L42) · 42
- [`main`](../../scripts/add-login-user.py#L66) · 66

### [scripts/check-monitor.py](../../scripts/check-monitor.py)

- [`Samples`](../../scripts/check-monitor.py#L9) · 9
- [`Samples.__init__`](../../scripts/check-monitor.py#L10) · 10
- [`Samples.handle_starttag`](../../scripts/check-monitor.py#L14) · 14
- [`main`](../../scripts/check-monitor.py#L22) · 22

### [scripts/check-permissions.py](../../scripts/check-permissions.py)

- [`POSITIONS`](../../scripts/check-permissions.py#L16) · 16
- [`positions_source`](../../scripts/check-permissions.py#L54) · 54
- [`DRY`](../../scripts/check-permissions.py#L60) · 60
- [`dry_source`](../../scripts/check-permissions.py#L93) · 93
- [`require_review`](../../scripts/check-permissions.py#L104) · 104
- [`terminal_guard`](../../scripts/check-permissions.py#L121) · 121
- [`recover_session`](../../scripts/check-permissions.py#L128) · 128
- [`recover_roles`](../../scripts/check-permissions.py#L147) · 147
- [`check`](../../scripts/check-permissions.py#L164) · 164
- [`main`](../../scripts/check-permissions.py#L250) · 250

### [scripts/check-python.py](../../scripts/check-python.py)

### [scripts/disable-phase-chain.sh](../../scripts/disable-phase-chain.sh)

### [scripts/enable-phase-chain.sh](../../scripts/enable-phase-chain.sh)

- [`restore`](../../scripts/enable-phase-chain.sh#L19) · 19

### [scripts/install-direct.sh](../../scripts/install-direct.sh)

### [scripts/install-headless.sh](../../scripts/install-headless.sh)

### [scripts/install-lab-login.sh](../../scripts/install-lab-login.sh)

### [scripts/install-login.sh](../../scripts/install-login.sh)

### [scripts/install-monitor.sh](../../scripts/install-monitor.sh)

- [`rollback`](../../scripts/install-monitor.sh#L45) · 45

### [scripts/install-mt5-demo.sh](../../scripts/install-mt5-demo.sh)

### [scripts/install-phase-lab.sh](../../scripts/install-phase-lab.sh)

### [scripts/install.sh](../../scripts/install.sh)

### [scripts/lab-launch.py](../../scripts/lab-launch.py)

- [`display`](../../scripts/lab-launch.py#L12) · 12
- [`main`](../../scripts/lab-launch.py#L35) · 35

### [scripts/mt5-check.sh](../../scripts/mt5-check.sh)

### [scripts/portable.py](../../scripts/portable.py)

- [`validate`](../../scripts/portable.py#L7) · 7
- [`provision`](../../scripts/portable.py#L36) · 36

### [scripts/prepare-phase-terminals.sh](../../scripts/prepare-phase-terminals.sh)

### [scripts/prepare-win.sh](../../scripts/prepare-win.sh)

### [scripts/rebind-demo.py](../../scripts/rebind-demo.py)

- [`HOME_DIR`](../../scripts/rebind-demo.py#L14) · 14
- [`DROP`](../../scripts/rebind-demo.py#L15) · 15
- [`APP`](../../scripts/rebind-demo.py#L16) · 16
- [`SERVER`](../../scripts/rebind-demo.py#L17) · 17
- [`need`](../../scripts/rebind-demo.py#L20) · 20
- [`digest`](../../scripts/rebind-demo.py#L25) · 25
- [`read_states`](../../scripts/rebind-demo.py#L29) · 29
- [`validate`](../../scripts/rebind-demo.py#L47) · 47
- [`WORKER`](../../scripts/rebind-demo.py#L60) · 60
- [`child`](../../scripts/rebind-demo.py#L91) · 91
- [`write_drop`](../../scripts/rebind-demo.py#L106) · 106
- [`main`](../../scripts/rebind-demo.py#L114) · 114

### [scripts/register_login.py](../../scripts/register_login.py)

- [`SITE`](../../scripts/register_login.py#L11) · 11
- [`STATE`](../../scripts/register_login.py#L12) · 12
- [`DOMAIN`](../../scripts/register_login.py#L13) · 13
- [`SLUG`](../../scripts/register_login.py#L14) · 14
- [`TITLE`](../../scripts/register_login.py#L15) · 15
- [`URL`](../../scripts/register_login.py#L16) · 16
- [`ROUTE`](../../scripts/register_login.py#L17) · 17
- [`OLD_LAB_ROUTE`](../../scripts/register_login.py#L32) · 32
- [`LAB_ROUTE`](../../scripts/register_login.py#L49) · 49
- [`prepare`](../../scripts/register_login.py#L55) · 55
- [`write`](../../scripts/register_login.py#L74) · 74
- [`check`](../../scripts/register_login.py#L87) · 87
- [`reload_site`](../../scripts/register_login.py#L94) · 94
- [`register`](../../scripts/register_login.py#L99) · 99
- [`login_domain`](../../scripts/register_login.py#L158) · 158

### [scripts/twosides-lab.service](../../scripts/twosides-lab.service)

### [scripts/update-account-dashboard.sh](../../scripts/update-account-dashboard.sh)

- [`rollback`](../../scripts/update-account-dashboard.sh#L28) · 28

### [scripts/update-demo-quotes.sh](../../scripts/update-demo-quotes.sh)

### [scripts/update-demo-review.sh](../../scripts/update-demo-review.sh)

- [`copy_files`](../../scripts/update-demo-review.sh#L57) · 57
- [`restore`](../../scripts/update-demo-review.sh#L61) · 61

### [scripts/update-lab-phases.sh](../../scripts/update-lab-phases.sh)

- [`restore`](../../scripts/update-lab-phases.sh#L105) · 105

### [scripts/upgrade-probe-wine.sh](../../scripts/upgrade-probe-wine.sh)

- [`recover`](../../scripts/upgrade-probe-wine.sh#L45) · 45

### [scripts/windows-requirements.txt](../../scripts/windows-requirements.txt)

## demo

### [demo/TwoSides.mq5](../../demo/TwoSides.mq5)

### [demo/desktop.sh](../../demo/desktop.sh)

### [demo/overview.py](../../demo/overview.py)

- [`BASE`](../../demo/overview.py#L8) · 8
- [`snapshot`](../../demo/overview.py#L11) · 11
- [`page`](../../demo/overview.py#L25) · 25
- [`Handler`](../../demo/overview.py#L47) · 47
- [`Handler.do_GET`](../../demo/overview.py#L48) · 48

### [demo/setup.sh](../../demo/setup.sh)

- [`find_mt5`](../../demo/setup.sh#L6) · 6

## tests

### [tests/demo.py](../../tests/demo.py)

### [tests/hpr_parity.py](../../tests/hpr_parity.py)

### [tests/login.py](../../tests/login.py)

### [tests/test.cjs](../../tests/test.cjs)

### [tests/test_account_dashboard.py](../../tests/test_account_dashboard.py)

- [`AccountDashboardTests`](../../tests/test_account_dashboard.py#L11) · 11
- [`AccountDashboardTests.setUp`](../../tests/test_account_dashboard.py#L12) · 12
- [`AccountDashboardTests.snapshot`](../../tests/test_account_dashboard.py#L23) · 23
- [`AccountDashboardTests.test_registration_polling_and_eligibility`](../../tests/test_account_dashboard.py#L29) · 29

### [tests/test_binding.py](../../tests/test_binding.py)

- [`BindingTests`](../../tests/test_binding.py#L4) · 4
- [`BindingTests.test_require_match_and_idle`](../../tests/test_binding.py#L5) · 5
- [`BindingTests.test_open_positions_block_switch`](../../tests/test_binding.py#L17) · 17

### [tests/test_chain.py](../../tests/test_chain.py)

- [`ChainTests`](../../tests/test_chain.py#L16) · 16
- [`ChainTests.setUp`](../../tests/test_chain.py#L17) · 17
- [`ChainTests.start`](../../tests/test_chain.py#L49) · 49
- [`ChainTests.step`](../../tests/test_chain.py#L53) · 53
- [`ChainTests.test_all_phase_targets_and_opposite_entry`](../../tests/test_chain.py#L57) · 57
- [`ChainTests.test_five_chain_and_two_losses_daily`](../../tests/test_chain.py#L73) · 73
- [`ChainTests.test_partial_never_replays`](../../tests/test_chain.py#L90) · 90
- [`ChainTests.test_duplicate_accounts_cannot_run_two_phases`](../../tests/test_chain.py#L98) · 98
- [`ChainTests.test_open_manual_trial_blocks_every_phase`](../../tests/test_chain.py#L104) · 104
- [`ChainTests.test_real_broker_mode_rejected_before_send`](../../tests/test_chain.py#L112) · 112
- [`ChainTests.test_runtime_requires_identity_and_unique_slot`](../../tests/test_chain.py#L118) · 118
- [`ChainTests.test_forms_for_all_three_phases`](../../tests/test_chain.py#L127) · 127
- [`ChainTests.test_simulator_defaults_and_automatic_day_rollover`](../../tests/test_chain.py#L136) · 136
- [`ChainTests.test_preflight_failure_count_and_safe_reconciliation`](../../tests/test_chain.py#L164) · 164
- [`ChainTests.test_auto_form_and_overview_waiting_state`](../../tests/test_chain.py#L177) · 177
- [`ChainTests.test_review_reconnects_after_restart_without_replay`](../../tests/test_chain.py#L191) · 191
- [`ChainTests.test_disconnected_inspection_never_releases`](../../tests/test_chain.py#L210) · 210
- [`ChainTests.test_installed_review_form_can_bootstrap_sessions`](../../tests/test_chain.py#L225) · 225
- [`ChainTests.test_delayed_candle_at_minute_boundary`](../../tests/test_chain.py#L241) · 241
- [`ChainTests.test_feed_timeout_backoff_and_invalid_data`](../../tests/test_chain.py#L256) · 256
- [`ChainTests.test_margin_rejection_before_arming`](../../tests/test_chain.py#L268) · 268
- [`ChainTests.test_margin_reconnects_before_spec_and_identifies_role`](../../tests/test_chain.py#L282) · 282
- [`ChainTests.test_automatic_readiness_and_fresh_target`](../../tests/test_chain.py#L297) · 297
- [`ChainTests.stopped_before_confirmation`](../../tests/test_chain.py#L311) · 311
- [`ChainTests.test_exact_closed_entry_recovered_once_and_resume_keeps_loss`](../../tests/test_chain.py#L330) · 330
- [`ChainTests.test_recovery_rejects_wrong_deal_identity`](../../tests/test_chain.py#L347) · 347
- [`ChainTests.test_prepare_failure_blocks_before_checks_and_orders`](../../tests/test_chain.py#L359) · 359
- [`ChainTests.reboot`](../../tests/test_chain.py#L365) · 365
- [`ChainTests.test_restart_active`](../../tests/test_chain.py#L369) · 369
- [`ChainTests.test_restart_pair_exit_only`](../../tests/test_chain.py#L375) · 375
- [`ChainTests.test_restart_after_personal_guard_keeps_monitoring_prop`](../../tests/test_chain.py#L387) · 387
- [`ChainTests.test_guard_status_is_visible_in_panel`](../../tests/test_chain.py#L400) · 400
- [`ChainTests.test_restart_pending_never_replay`](../../tests/test_chain.py#L411) · 411
- [`ChainTests.test_demo8_recovery_and_overview`](../../tests/test_chain.py#L422) · 422
- [`ChainTests.test_conflicting_exit_never_accounted`](../../tests/test_chain.py#L449) · 449
- [`ChainTests.test_binding_failure_keeps_previous`](../../tests/test_chain.py#L455) · 455
- [`ChainTests.test_restart_after_loss_resume_keeps_target`](../../tests/test_chain.py#L465) · 465
- [`ChainTests.test_missing_history_no_reset`](../../tests/test_chain.py#L477) · 477
- [`ChainTests.test_bind_worker_checks_session_and_exposure`](../../tests/test_chain.py#L488) · 488
- [`ChainTests.test_recover_from_bounded_history_when_filters_are_empty`](../../tests/test_chain.py#L511) · 511
- [`ChainTests.test_automatic_debit_recovery_and_explicit_start`](../../tests/test_chain.py#L520) · 520
- [`ChainTests.test_fresh_start_archives_review_and_reads_new_balance`](../../tests/test_chain.py#L534) · 534
- [`ChainTests.test_fresh_start_keeps_risk_limit`](../../tests/test_chain.py#L546) · 546
- [`ChainTests.test_reset_completed_phases_and_replace_phase_two_account`](../../tests/test_chain.py#L558) · 558
- [`ChainTests.test_reset_rejects_unverified_account`](../../tests/test_chain.py#L571) · 571
- [`ChainTests.test_phase_result_and_restart_are_visible_in_both_dashboards`](../../tests/test_chain.py#L580) · 580
- [`ChainTests.test_overview_registration_and_registered_phase_selection`](../../tests/test_chain.py#L603) · 603
- [`ChainTests.test_new_dashboard_database_has_no_legacy_data`](../../tests/test_chain.py#L626) · 626
- [`ChainTests.test_phase_one_pin_mismatch_preserves_registered_account`](../../tests/test_chain.py#L642) · 642

### [tests/test_direct.py](../../tests/test_direct.py)

- [`Terminal`](../../tests/test_direct.py#L18) · 18
- [`Terminal.__init__`](../../tests/test_direct.py#L32) · 32
- [`Terminal.initialize`](../../tests/test_direct.py#L50) · 50
- [`Terminal.shutdown`](../../tests/test_direct.py#L53) · 53
- [`Terminal.terminal_info`](../../tests/test_direct.py#L56) · 56
- [`Terminal.account_info`](../../tests/test_direct.py#L59) · 59
- [`Terminal.orders_get`](../../tests/test_direct.py#L62) · 62
- [`Terminal.positions_get`](../../tests/test_direct.py#L65) · 65
- [`Terminal.history_deals_get`](../../tests/test_direct.py#L68) · 68
- [`Terminal.symbol_select`](../../tests/test_direct.py#L71) · 71
- [`Terminal.symbol_info`](../../tests/test_direct.py#L74) · 74
- [`Terminal.symbol_info_tick`](../../tests/test_direct.py#L85) · 85
- [`Terminal.order_calc_profit`](../../tests/test_direct.py#L92) · 92
- [`Terminal.order_check`](../../tests/test_direct.py#L95) · 95
- [`Terminal.exit`](../../tests/test_direct.py#L98) · 98
- [`Terminal.order_send`](../../tests/test_direct.py#L117) · 117
- [`DirectTests`](../../tests/test_direct.py#L168) · 168
- [`DirectTests.setUp`](../../tests/test_direct.py#L169) · 169
- [`DirectTests.connect`](../../tests/test_direct.py#L188) · 188
- [`DirectTests.start`](../../tests/test_direct.py#L197) · 197
- [`DirectTests.step`](../../tests/test_direct.py#L202) · 202
- [`DirectTests.test_pair_and_close`](../../tests/test_direct.py#L206) · 206
- [`DirectTests.test_expired_at_worker_boundary`](../../tests/test_direct.py#L232) · 232
- [`DirectTests.test_follow_with_broker_guard`](../../tests/test_direct.py#L245) · 245
- [`DirectTests.test_manual_prop_close`](../../tests/test_direct.py#L260) · 260
- [`DirectTests.test_guard_recomputed_after_prop_loss`](../../tests/test_direct.py#L270) · 270
- [`DirectTests.test_guard_exit_waits_for_prop_without_duplicate_orders`](../../tests/test_direct.py#L283) · 283
- [`DirectTests.test_delayed_prop_status_after_both_broker_exits`](../../tests/test_direct.py#L298) · 298
- [`DirectTests.test_early_guard_and_later_prop_close_between_polls`](../../tests/test_direct.py#L307) · 307
- [`DirectTests.test_guard_works_with_prop_connection_lost`](../../tests/test_direct.py#L318) · 318
- [`DirectTests.test_missing_or_changed_broker_guard_halts`](../../tests/test_direct.py#L330) · 330
- [`DirectTests.test_invalid_guard_never_sends`](../../tests/test_direct.py#L337) · 337
- [`DirectTests.test_guard_not_confirmed_does_not_pair`](../../tests/test_direct.py#L347) · 347
- [`DirectTests.test_definitive_follower_rejection_rolls_back_prop_once`](../../tests/test_direct.py#L353) · 353
- [`DirectTests.test_guard_closes_between_observation_and_close_request`](../../tests/test_direct.py#L361) · 361
- [`DirectTests.test_follower_filled_then_timeout_never_rolls_back_blindly`](../../tests/test_direct.py#L374) · 374
- [`DirectTests.test_rollback_timeout_never_resubmits`](../../tests/test_direct.py#L385) · 385
- [`DirectTests.test_prop_exit_during_follower_fill`](../../tests/test_direct.py#L400) · 400
- [`DirectTests.test_recover_observation_only`](../../tests/test_direct.py#L411) · 411
- [`DirectTests.test_unknown_close_never_resubmitted`](../../tests/test_direct.py#L426) · 426
- [`DirectTests.test_missing_personal_fields_ui`](../../tests/test_direct.py#L436) · 436
- [`DirectTests.test_restart`](../../tests/test_direct.py#L450) · 450
- [`DirectTests.test_stop_between`](../../tests/test_direct.py#L457) · 457
- [`DirectTests.test_no_personal_after_prop_exit`](../../tests/test_direct.py#L463) · 463
- [`DirectTests.test_wrong_account`](../../tests/test_direct.py#L469) · 469
- [`DirectTests.test_permission`](../../tests/test_direct.py#L475) · 475
- [`DirectTests.test_unrelated_position`](../../tests/test_direct.py#L480) · 480
- [`DirectTests.test_personal_first`](../../tests/test_direct.py#L488) · 488
- [`DirectTests.test_close_rejection`](../../tests/test_direct.py#L495) · 495
- [`DirectTests.test_net_short`](../../tests/test_direct.py#L504) · 504
- [`DirectTests.test_limits`](../../tests/test_direct.py#L510) · 510
- [`DirectTests.test_hpr_missing`](../../tests/test_direct.py#L525) · 525
- [`DirectTests.test_risk_ceiling`](../../tests/test_direct.py#L532) · 532
- [`DirectTests.test_changed_type_does_not_change_permissions`](../../tests/test_direct.py#L538) · 538
- [`DirectTests.test_direct_post`](../../tests/test_direct.py#L545) · 545
- [`DirectTests.test_form`](../../tests/test_direct.py#L560) · 560
- [`failure`](../../tests/test_direct.py#L585) · 585

### [tests/test_gateway_lab.py](../../tests/test_gateway_lab.py)

- [`Gateway`](../../tests/test_gateway_lab.py#L11) · 11
- [`Gateway.test_shared_domain`](../../tests/test_gateway_lab.py#L13) · 13
- [`Gateway.setUp`](../../tests/test_gateway_lab.py#L21) · 21
- [`Gateway.test_isolation`](../../tests/test_gateway_lab.py#L29) · 29
- [`Gateway.test_prefix`](../../tests/test_gateway_lab.py#L43) · 43
- [`Gateway.test_post`](../../tests/test_gateway_lab.py#L52) · 52
- [`Gateway.test_acl`](../../tests/test_gateway_lab.py#L73) · 73
- [`Gateway.test_normal_files`](../../tests/test_gateway_lab.py#L90) · 90
- [`Gateway.test_coexist`](../../tests/test_gateway_lab.py#L99) · 99
- [`Gateway.test_explicit_subject`](../../tests/test_gateway_lab.py#L118) · 118
- [`Gateway.test_diagnostics`](../../tests/test_gateway_lab.py#L134) · 134
- [`Gateway.test_legacy_migration`](../../tests/test_gateway_lab.py#L147) · 147

### [tests/test_headless.py](../../tests/test_headless.py)

- [`Headless`](../../tests/test_headless.py#L13) · 13
- [`Headless.setUp`](../../tests/test_headless.py#L14) · 14
- [`Headless.test_exact_signal`](../../tests/test_headless.py#L26) · 26
- [`Headless.test_reject_stale_future_missing_open_duplicates`](../../tests/test_headless.py#L32) · 32
- [`Headless.test_live_candle_ignored`](../../tests/test_headless.py#L39) · 39
- [`Headless.test_portable`](../../tests/test_headless.py#L43) · 43
- [`Headless.test_probe_only`](../../tests/test_headless.py#L64) · 64
- [`Headless.test_probe_post`](../../tests/test_headless.py#L82) · 82
- [`Headless.test_numeric_failure_only`](../../tests/test_headless.py#L95) · 95
- [`Headless.test_snapshot_process_and_display`](../../tests/test_headless.py#L109) · 109
- [`Headless.test_pipe_diagnostics`](../../tests/test_headless.py#L139) · 139
- [`Headless.test_async_duplicate`](../../tests/test_headless.py#L147) · 147
- [`Headless.test_existing_session`](../../tests/test_headless.py#L177) · 177

### [tests/test_lab.py](../../tests/test_lab.py)

- [`DAY`](../../tests/test_lab.py#L10) · 10
- [`CFG`](../../tests/test_lab.py#L11) · 11
- [`payload`](../../tests/test_lab.py#L17) · 17
- [`Fake`](../../tests/test_lab.py#L37) · 37
- [`Fake.__init__`](../../tests/test_lab.py#L38) · 38
- [`Fake.fill`](../../tests/test_lab.py#L42) · 42
- [`TestLab`](../../tests/test_lab.py#L58) · 58
- [`TestLab.setUp`](../../tests/test_lab.py#L59) · 59
- [`TestLab.open`](../../tests/test_lab.py#L70) · 70
- [`TestLab.read`](../../tests/test_lab.py#L75) · 75
- [`TestLab.prepare`](../../tests/test_lab.py#L89) · 89
- [`TestLab.arm`](../../tests/test_lab.py#L94) · 94
- [`TestLab.step`](../../tests/test_lab.py#L98) · 98
- [`TestLab.settle`](../../tests/test_lab.py#L102) · 102
- [`TestLab.test_registration`](../../tests/test_lab.py#L106) · 106
- [`TestLab.test_separate_test`](../../tests/test_lab.py#L119) · 119
- [`TestLab.test_direction_independence`](../../tests/test_lab.py#L128) · 128
- [`TestLab.test_no_transfer`](../../tests/test_lab.py#L144) · 144
- [`TestLab.test_limits`](../../tests/test_lab.py#L153) · 153
- [`TestLab.test_stop`](../../tests/test_lab.py#L167) · 167
- [`TestLab.test_disconnect`](../../tests/test_lab.py#L173) · 173
- [`TestLab.test_disconnect_between`](../../tests/test_lab.py#L180) · 180
- [`TestLab.test_replay`](../../tests/test_lab.py#L192) · 192
- [`TestLab.test_filter`](../../tests/test_lab.py#L203) · 203
- [`TestLab.test_ui`](../../tests/test_lab.py#L216) · 216
- [`TestLab.test_reader`](../../tests/test_lab.py#L245) · 245
- [`TestLab.test_local_hpr`](../../tests/test_lab.py#L267) · 267
- [`TestLab.test_concurrent`](../../tests/test_lab.py#L282) · 282
- [`TestLab.test_ui_lifecycle`](../../tests/test_lab.py#L295) · 295
- [`TestLab.test_stop_in_flight`](../../tests/test_lab.py#L329) · 329
- [`TestLab.test_reader_pipe`](../../tests/test_lab.py#L341) · 341
- [`TestLab.test_repeated_settlement`](../../tests/test_lab.py#L355) · 355
- [`TestLab.test_stale`](../../tests/test_lab.py#L364) · 364
- [`failure`](../../tests/test_lab.py#L370) · 370

### [tests/test_manual.py](../../tests/test_manual.py)

- [`Demo`](../../tests/test_manual.py#L16) · 16
- [`Demo.order_send`](../../tests/test_manual.py#L19) · 19
- [`ManualTests`](../../tests/test_manual.py#L30) · 30
- [`ManualTests.setUp`](../../tests/test_manual.py#L31) · 31
- [`ManualTests.call`](../../tests/test_manual.py#L54) · 54
- [`ManualTests.boot`](../../tests/test_manual.py#L59) · 59
- [`ManualTests.snapshot`](../../tests/test_manual.py#L65) · 65
- [`ManualTests.wait_poll`](../../tests/test_manual.py#L71) · 71
- [`ManualTests.start`](../../tests/test_manual.py#L78) · 78
- [`ManualTests.trial`](../../tests/test_manual.py#L81) · 81
- [`ManualTests.test_buy_close`](../../tests/test_manual.py#L84) · 84
- [`ManualTests.test_sell_tp_restart`](../../tests/test_manual.py#L103) · 103
- [`ManualTests.test_real_block`](../../tests/test_manual.py#L114) · 114
- [`ManualTests.test_disabled`](../../tests/test_manual.py#L121) · 121
- [`ManualTests.test_pin`](../../tests/test_manual.py#L128) · 128
- [`ManualTests.test_interrupted`](../../tests/test_manual.py#L134) · 134
- [`ManualTests.test_partial`](../../tests/test_manual.py#L141) · 141
- [`ManualTests.test_uncertain`](../../tests/test_manual.py#L150) · 150
- [`ManualTests.test_recover_missing_terminal`](../../tests/test_manual.py#L160) · 160
- [`ManualTests.test_stale`](../../tests/test_manual.py#L179) · 179
- [`ManualTests.test_forms`](../../tests/test_manual.py#L187) · 187
- [`ManualTests.delayed`](../../tests/test_manual.py#L207) · 207
- [`ManualTests.run_pair`](../../tests/test_manual.py#L225) · 225
- [`ManualTests.test_empty_history_done`](../../tests/test_manual.py#L232) · 232
- [`ManualTests.test_late_history`](../../tests/test_manual.py#L239) · 239
- [`ManualTests.test_ticket_history`](../../tests/test_manual.py#L244) · 244
- [`ManualTests.test_wrong_identifier`](../../tests/test_manual.py#L249) · 249
- [`ManualTests.test_wrong_comment`](../../tests/test_manual.py#L255) · 255
- [`ManualTests.test_conflicting_order_history`](../../tests/test_manual.py#L266) · 266
- [`ManualTests.test_recheck_before_release`](../../tests/test_manual.py#L273) · 273
- [`ManualTests.test_review_form_with_position`](../../tests/test_manual.py#L296) · 296
- [`ManualTests.test_restart_in_flight`](../../tests/test_manual.py#L311) · 311
- [`ManualTests.test_close_waits_for_history_without_resend`](../../tests/test_manual.py#L323) · 323
- [`ManualTests.test_review_uses_monitor_without_trade_or_unlock`](../../tests/test_manual.py#L340) · 340
- [`ManualTests.test_review_wrong_pin_never_starts_monitor`](../../tests/test_manual.py#L356) · 356
- [`ManualTests.test_unavailable_history_requires_exact_live_identity`](../../tests/test_manual.py#L366) · 366

### [tests/test_monitor.py](../../tests/test_monitor.py)

- [`MonitorTests`](../../tests/test_monitor.py#L12) · 12
- [`MonitorTests.setUp`](../../tests/test_monitor.py#L13) · 13
- [`MonitorTests.open_db`](../../tests/test_monitor.py#L25) · 25
- [`MonitorTests.snapshot`](../../tests/test_monitor.py#L29) · 29
- [`MonitorTests.toggle`](../../tests/test_monitor.py#L35) · 35
- [`MonitorTests.wait`](../../tests/test_monitor.py#L38) · 38
- [`MonitorTests.test_explicit_and_restart`](../../tests/test_monitor.py#L45) · 45
- [`MonitorTests.test_concurrent_merge_and_no_stale_write`](../../tests/test_monitor.py#L69) · 69
- [`MonitorTests.test_identity_hold`](../../tests/test_monitor.py#L97) · 97
- [`MonitorTests.test_duplicate`](../../tests/test_monitor.py#L109) · 109
- [`MonitorTests.test_reconnect`](../../tests/test_monitor.py#L117) · 117
- [`MonitorTests.test_dashboard`](../../tests/test_monitor.py#L130) · 130
- [`MonitorTests.test_update`](../../tests/test_monitor.py#L145) · 145
- [`MonitorTests.test_enrollment_http_and_health`](../../tests/test_monitor.py#L154) · 154
- [`MonitorTests.test_three_phase_accounts_polling_and_isolation`](../../tests/test_monitor.py#L174) · 174
- [`MonitorTests.test_phase_toggle_does_not_discard_other_phase_read`](../../tests/test_monitor.py#L204) · 204

### [tests/test_permissions.py](../../tests/test_permissions.py)

- [`Permissions`](../../tests/test_permissions.py#L11) · 11
- [`Permissions.setUp`](../../tests/test_permissions.py#L12) · 12
- [`Permissions.test_permissions`](../../tests/test_permissions.py#L25) · 25
- [`Permissions.test_mismatch`](../../tests/test_permissions.py#L32) · 32
- [`Permissions.test_enable_once`](../../tests/test_permissions.py#L39) · 39
- [`Permissions.test_refuse_unsafe_toggle`](../../tests/test_permissions.py#L54) · 54
- [`Permissions.test_focus_race`](../../tests/test_permissions.py#L64) · 64
- [`Permissions.test_openbox_focus`](../../tests/test_permissions.py#L72) · 72
- [`Permissions.test_held_keys`](../../tests/test_permissions.py#L91) · 91
- [`Permissions.test_dry`](../../tests/test_permissions.py#L97) · 97
- [`Permissions.test_positions`](../../tests/test_permissions.py#L119) · 119
- [`ReviewRecovery`](../../tests/test_permissions.py#L140) · 140
- [`ReviewRecovery.setUp`](../../tests/test_permissions.py#L141) · 141
- [`ReviewRecovery.test_only_explicit_recovery_can_launch`](../../tests/test_permissions.py#L144) · 144
- [`ReviewRecovery.test_duplicate_blocks_both`](../../tests/test_permissions.py#L151) · 151
- [`ReviewRecovery.test_missing_session_after_init`](../../tests/test_permissions.py#L156) · 156
- [`ReviewRecovery.test_review_gate`](../../tests/test_permissions.py#L161) · 161
- [`ReviewRecovery.test_liveupdate_only_on_timeout_and_unique_terminal`](../../tests/test_permissions.py#L171) · 171
- [`ReviewRecovery.test_positions_retains_numeric_init_error_only`](../../tests/test_permissions.py#L185) · 185
- [`ReviewRecovery.test_runtime_preparation_targets_slot_and_checks_result`](../../tests/test_permissions.py#L198) · 198
- [`ReviewRecovery.test_isolated_host_without_site_packages`](../../tests/test_permissions.py#L219) · 219
- [`ReviewRecovery.test_upgrade_uses_lab_interpreter`](../../tests/test_permissions.py#L230) · 230

### [tests/test_quotes.py](../../tests/test_quotes.py)

- [`tick`](../../tests/test_quotes.py#L7) · 7
- [`Quotes`](../../tests/test_quotes.py#L11) · 11
- [`Quotes.read`](../../tests/test_quotes.py#L12) · 12
- [`Quotes.test_demo_clock`](../../tests/test_quotes.py#L21) · 21
- [`Quotes.test_frozen_and_stale`](../../tests/test_quotes.py#L26) · 26
- [`Quotes.test_utc_and_non_demo`](../../tests/test_quotes.py#L32) · 32

## .github

### [.github/workflows/release-lab.yml](../../.github/workflows/release-lab.yml)

### [.github/workflows/release.yml](../../.github/workflows/release.yml)

## docs

### [docs/ACCOUNT-DASHBOARD.md](../../docs/ACCOUNT-DASHBOARD.md)

### [docs/ARCHITECTURE-STATUS.md](../../docs/ARCHITECTURE-STATUS.md)

### [docs/DEMO.md](../../docs/DEMO.md)

### [docs/DIRECT.md](../../docs/DIRECT.md)

### [docs/HEADLESS.md](../../docs/HEADLESS.md)

### [docs/MANUAL.md](../../docs/MANUAL.md)

### [docs/MONITOR.md](../../docs/MONITOR.md)

### [docs/MT5.md](../../docs/MT5.md)

### [docs/PERSONAL-GUARD.md](../../docs/PERSONAL-GUARD.md)

### [docs/PHASE-LAB.md](../../docs/PHASE-LAB.md)

### [docs/RELEASE-LAB-CHECKPOINT.md](../../docs/RELEASE-LAB-CHECKPOINT.md)

### [docs/RELEASE-LAB-NEXT.md](../../docs/RELEASE-LAB-NEXT.md)

### [docs/VPS.md](../../docs/VPS.md)
