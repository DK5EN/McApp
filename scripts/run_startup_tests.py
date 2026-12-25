"""Headless driver for MCProxy's built-in startup test suites.

The app only runs these when stdout is a TTY; this driver invokes them
directly so agents/CI can verify behavior without starting the full app
(no /etc/mcapp config needed).

Usage: uv run python scripts/run_startup_tests.py
Exit code 0 = all suites passed. Detail output only appears on a TTY
(wrap with `script -q /dev/null` to force it).

One suite can report SKIPPED rather than PASS/FAIL: `config_migration`
drives bash-4-only installer code and macOS only ships bash 3.2. A skip
does not fail the gate, prints a banner on stderr, and is labelled
"SKIPPED - NOT VERIFIED" so it can never be mistaken for coverage. On
Linux (CI, production) that suite has no skip path and must pass.

This is the canonical, exit-code-gated test runner (all suites). It is
fully offline: the command suite stubs the weather fetch, so no network
is required. The callsign must be the bare admin call (no SSID) and the
user info text must contain "Node" — the built-in test cases assume both.
"""

import asyncio
import shutil
import sys

from applink_adapter_tests import run_applink_adapter_tests
from applink_discovery_tests import run_applink_discovery_tests
from applink_fake_node_tests import run_applink_fake_node_tests
from applink_proto_tests import run_applink_proto_tests
from applink_routes_tests import run_applink_routes_tests
from ble_bleak_tests import run_ble_bleak_tests
from ble_mcapp_wave_b_tests import run_ble_mcapp_wave_b_tests
from ble_reconnect_recovery_tests import run_ble_reconnect_recovery_tests
from ble_service_tests import run_ble_service_tests
from ble_unit_template_tests import run_ble_unit_template_tests
from bootstrap_apt_conffile_tests import run_bootstrap_apt_conffile_tests
from bootstrap_arch_tests import run_bootstrap_arch_tests
from bootstrap_bloat_tests import run_bootstrap_bloat_tests
from bootstrap_config_backup_tests import run_bootstrap_config_backup_tests
from bootstrap_converge_steps_tests import run_bootstrap_converge_steps_tests
from bootstrap_firewall_tests import run_bootstrap_firewall_tests
from bootstrap_logdirs_tests import run_bootstrap_logdirs_tests
from bootstrap_network_safety_tests import run_bootstrap_network_safety_tests
from bootstrap_pinning_tests import run_bootstrap_pinning_tests
from bootstrap_port_warning_tests import run_bootstrap_port_warning_tests
from bootstrap_preflight_tests import run_bootstrap_preflight_tests
from bootstrap_ramlog_tests import run_bootstrap_ramlog_tests
from bootstrap_ssh_hardening_tests import run_bootstrap_ssh_hardening_tests
from bootstrap_ssh_rootonly_tests import run_bootstrap_ssh_rootonly_tests
from bootstrap_tmpdir_tests import run_bootstrap_tmpdir_tests
from bootstrap_tunnel_backup_tests import run_bootstrap_tunnel_backup_tests
from bootstrap_venv_tests import run_bootstrap_venv_tests
from bootstrap_version_check_tests import run_bootstrap_version_check_tests
from caddy_config_tests import run_caddy_config_tests
from check_suite_registration_tests import run_check_suite_registration_tests
from clock_sync_tests import run_clock_sync_tests
from config_migration_tests import run_config_migration_tests
from deploy_order_tests import run_deploy_order_tests
from deploy_slot_guard_tests import run_deploy_slot_guard_tests
from health_probe_tests import run_health_probe_tests
from register_types_tests import run_register_types_tests_async
from release_notes_tests import run_release_notes_tests
from release_prep_tests import run_release_prep_tests
from release_tag_cleanup_tests import run_release_tag_cleanup_tests
from replay_stall_tests import run_replay_stall_tests
from slot_info_tests import run_slot_info_tests
from slot_meta_atomic_tests import run_slot_meta_atomic_tests
from ssl_tunnel_restart_tests import run_ssl_tunnel_restart_tests
from system_converge_tests import run_system_converge_tests
from transport_manager_r1_tests import run_transport_manager_r1_tests
from transport_manager_tests import run_transport_manager_tests
from update_runner_tests import run_update_runner_tests
from webapp_deploy_tests import run_webapp_deploy_tests

from mcapp.applink_nodes_tests import run_applink_nodes_tests
from mcapp.applink_r1_tests import run_applink_r1_tests
from mcapp.applink_service_tests import run_applink_service_tests
from mcapp.aprs_symbol_tests import run_aprs_symbol_tests
from mcapp.backpressure_tests import run_backpressure_tests
from mcapp.ble_client_retry_tests import run_ble_client_retry_tests
from mcapp.ble_hydration_tests import run_ble_hydration_tests
from mcapp.ble_protocol_tests import run_ble_protocol_tests
from mcapp.ble_transport_status_tests import run_ble_transport_status_tests
from mcapp.blocklist_history_tests import run_blocklist_history_tests
from mcapp.box_feed_contract_tests import run_box_feed_contract_tests
from mcapp.classifier.tests import run_all_tests as run_classifier_tests
from mcapp.classifier_routes_tests import run_classifier_routes_tests
from mcapp.commands.dedup_tests import run_dedup_tests
from mcapp.commands.handler import create_command_handler
from mcapp.commands.hashtag_dst_tests import run_hashtag_dst_tests
from mcapp.commands.linkcheck_guard_tests import run_linkcheck_guard_tests
from mcapp.commands.linkcheck_session_tests import run_linkcheck_session_tests
from mcapp.commands.parsing_tests import run_parsing_tests
from mcapp.commands.response_tests import run_response_tests
from mcapp.commands.routing_tests import run_routing_tests
from mcapp.console_parse_tests import run_console_parse_tests
from mcapp.console_parse_v1_tests import run_console_parse_v1_tests
from mcapp.console_session_v1_tests import run_console_session_v1_tests
from mcapp.contract_parity_tests import run_contract_parity_tests
from mcapp.dedup_contract_tests import run_dedup_contract_tests
from mcapp.end_review_e1a_tests import run_end_review_e1a_tests
from mcapp.frame_decode_tests import run_frame_decode_tests
from mcapp.group_labels_tests import run_group_labels_tests
from mcapp.hey_path_tests import run_hey_path_tests
from mcapp.identity_tests import run_identity_tests
from mcapp.inbound_clamp_tests import run_inbound_clamp_tests
from mcapp.input_bounds_tests import run_input_bounds_tests
from mcapp.internet_feed_routes_tests import run_internet_feed_routes_tests
from mcapp.internet_feed_tests import run_internet_feed_tests
from mcapp.internet_feed_wiring_tests import run_internet_feed_wiring_tests
from mcapp.internet_positions_tests import run_internet_positions_tests
from mcapp.lan_origin_more_tests import run_lan_origin_more_tests
from mcapp.linkcheck_sse_tests import run_linkcheck_sse_tests
from mcapp.linkcheck_tests import run_linkcheck_tests
from mcapp.main import MessageRouter
from mcapp.mc5_link_tests import run_mc5_link_tests
from mcapp.mc5_proof_tests import run_mc5_proof_tests
from mcapp.mc5_raw_text_tests import run_mc5_raw_text_tests
from mcapp.mc5_routes_tests import run_mc5_routes_tests
from mcapp.mc5_send_guard_tests import run_mc5_send_guard_tests
from mcapp.mc5_send_loss_tests import run_mc5_send_loss_tests
from mcapp.mc5_send_order_tests import run_mc5_send_order_tests
from mcapp.mc5_send_tests import run_mc5_send_tests
from mcapp.mc5_service_tests import run_mc5_service_tests
from mcapp.mc5_store_tests import run_mc5_store_tests
from mcapp.mc5_transfer_tests import run_mc5_transfer_tests
from mcapp.mecp_tests import run_mecp_tests
from mcapp.messages_page_frame_tests import run_messages_page_frame_tests
from mcapp.meteo_tests import run_meteo_tests
from mcapp.mh_register_tests import run_mh_register_tests
from mcapp.msg_core_tests import run_msg_core_tests
from mcapp.node_admin_guard_tests import run_node_admin_guard_tests
from mcapp.node_admin_observed_tests import run_node_admin_observed_tests
from mcapp.node_admin_routes_tests import run_node_admin_routes_tests
from mcapp.node_admin_service_tests import run_node_admin_service_tests
from mcapp.node_admin_state_tests import run_node_admin_state_tests
from mcapp.node_admin_wiring_tests import run_node_admin_wiring_tests
from mcapp.node_console_tests import run_node_console_tests
from mcapp.node_console_v1_tests import run_node_console_v1_tests
from mcapp.origin_guard_tests import run_origin_guard_tests
from mcapp.push_bounded_read_tests import run_push_bounded_read_tests
from mcapp.push_endpoint_tests import run_push_endpoint_tests
from mcapp.push_tests import run_push_tests
from mcapp.qrz_generation_tests import run_qrz_generation_tests
from mcapp.qrz_tests import run_qrz_tests
from mcapp.remote_cmd_tests import run_remote_cmd_tests
from mcapp.rm1_suppression_tests import run_rm1_suppression_tests
from mcapp.rm_blocklist_tests import run_rm_blocklist_tests
from mcapp.route_table_tests import run_route_table_tests
from mcapp.secret_redact_tests import run_secret_redact_tests
from mcapp.secret_redact_v1_tests import run_secret_redact_v1_tests
from mcapp.send_path_tests import run_send_path_tests
from mcapp.server_imports_tests import run_server_imports_tests
from mcapp.sqlite_storage import run_startup_tests as run_storage_tests
from mcapp.sse_format_tests import run_sse_format_tests
from mcapp.sse_handler import run_startup_tests as run_sse_tests
from mcapp.sse_routes.labels_tests import run_labels_routes_tests
from mcapp.sse_routes.timezone_tests import run_timezone_tests
from mcapp.stall_http_tests import run_stall_http_tests
from mcapp.stall_tests import run_stall_tests
from mcapp.startup_offloop_tests import run_startup_offloop_tests
from mcapp.station_overlay_tests import run_station_overlay_tests
from mcapp.station_tests import run_station_tests
from mcapp.storage.ack_match_vectors_tests import run_ack_match_vector_tests
from mcapp.storage.ack_status_tests import run_ack_status_tests
from mcapp.storage.classifier_batch_tests import run_classifier_batch_tests
from mcapp.storage.classifier_tags_tests import run_classifier_tags_tests
from mcapp.storage.connection_lifecycle_tests import run_connection_lifecycle_tests
from mcapp.storage.conv_dedup_tests import run_conv_dedup_tests
from mcapp.storage.conversation_key_tests import run_conversation_key_tests
from mcapp.storage.convkey_backfill_tests import run_convkey_backfill_tests
from mcapp.storage.delivery_rank_pin_tests import run_delivery_rank_pin_tests
from mcapp.storage.echo_id_fill_tests import run_echo_id_fill_tests
from mcapp.storage.ingest_dedup_tests import run_ingest_dedup_tests
from mcapp.storage.internet_feed_state_tests import run_internet_feed_state_tests
from mcapp.storage.keyed_summary_tests import run_keyed_summary_tests
from mcapp.storage.label_overrides_tests import run_label_overrides_tests
from mcapp.storage.linkcheck_ingest_tests import run_linkcheck_ingest_tests
from mcapp.storage.live_classification_tests import run_live_classification_tests
from mcapp.storage.message_axes_tests import run_message_axes_tests
from mcapp.storage.mh_ingest_tests import run_mh_ingest_tests
from mcapp.storage.mheard_attribution_tests import run_mheard_attribution_tests
from mcapp.storage.migration_chain_tests import run_migration_chain_tests
from mcapp.storage.node_admin_hook_tests import run_node_admin_hook_tests
from mcapp.storage.node_admin_storage_tests import run_node_admin_storage_tests
from mcapp.storage.origin_tests import run_origin_tests
from mcapp.storage.page_cursor_tests import run_page_cursor_tests
from mcapp.storage.query_tests import run_query_tests
from mcapp.storage.read_cursor_tests import run_read_cursor_tests
from mcapp.storage.relayed_signal_tests import run_relayed_signal_tests
from mcapp.storage.signal_rollup_tests import run_signal_rollup_tests
from mcapp.storage.signal_via_tests import run_signal_via_tests
from mcapp.storage.store_notice_tests import run_store_notice_tests
from mcapp.storage.suppression_tests import run_suppression_predicate_tests
from mcapp.storage.telemetry_fill_tests import run_telemetry_fill_tests
from mcapp.storage.telemetry_reconcile_tests import run_telemetry_reconcile_tests
from mcapp.storage.unread_suppression_tests import run_unread_suppression_tests
from mcapp.storage.uptime_gateway_tests import run_uptime_gateway_tests
from mcapp.storage.uptime_tests import run_uptime_tests
from mcapp.storage.www_ingest_tests import run_www_ingest_tests
from mcapp.telemetry_cache_stale_tests import run_telemetry_cache_stale_tests
from mcapp.telemetry_cache_tests import run_telemetry_cache_tests
from mcapp.telemetry_fill_service_tests import run_telemetry_fill_service_tests
from mcapp.telemetry_read_tests import run_telemetry_read_tests
from mcapp.template_override_tests import run_template_override_tests
from mcapp.udp_handler_tests import run_startup_tests as run_udp_handler_tests
from mcapp.udp_parsing_tests import run_udp_parsing_tests
from mcapp.weblite_tests import run_weblite_tests
from mcapp.wire_log_tests import run_wire_log_tests
from mcapp.wire_monitor_tests import run_wire_monitor_tests


def _bash_status(ok: bool) -> str:
    """Label for the bash-driven bootstrap suites: without bash they return True
    untested, which must never read as PASS (T-04)."""
    if shutil.which("bash") is None:
        return "SKIPPED - NOT VERIFIED"
    return "PASS" if ok else "FAIL"


async def main() -> int:  # noqa: PLR0915 - flat suite registry; one visible line per suite is the point
    router = MessageRouter(None)
    router.set_callsign("DK5EN")
    suppression_ok = router.test_suppression_logic()
    print(f"suppression: {'PASS' if suppression_ok else 'FAIL'}")

    send_path_ok = await run_send_path_tests()
    print(f"send_path: {'PASS' if send_path_ok else 'FAIL'}")

    stall_ok = await run_stall_tests()
    print(f"stalls: {'PASS' if stall_ok else 'FAIL'}")

    stall_http_ok = await run_stall_http_tests()
    print(f"stall_http: {'PASS' if stall_http_ok else 'FAIL'}")

    qrz_ok = await run_qrz_tests()
    print(f"qrz: {'PASS' if qrz_ok else 'FAIL'}")

    sse_format_ok = await run_sse_format_tests()
    print(f"sse_format: {'PASS' if sse_format_ok else 'FAIL'}")

    contract_parity_ok = run_contract_parity_tests()
    print(f"contract_parity: {'PASS' if contract_parity_ok else 'FAIL'}")

    dedup_contract_ok = run_dedup_contract_tests()
    print(f"dedup_contract: {'PASS' if dedup_contract_ok else 'FAIL'}")

    box_feed_contract_ok = run_box_feed_contract_tests()
    print(f"box_feed_contract: {'PASS' if box_feed_contract_ok else 'FAIL'}")

    msg_core_ok = run_msg_core_tests()
    print(f"msg_core: {'PASS' if msg_core_ok else 'FAIL'}")

    linkcheck_ok = run_linkcheck_tests()
    print(f"linkcheck: {'PASS' if linkcheck_ok else 'FAIL'}")

    linkcheck_session_ok = await run_linkcheck_session_tests()
    print(f"linkcheck_session: {'PASS' if linkcheck_session_ok else 'FAIL'}")

    aprs_symbol_ok = await run_aprs_symbol_tests()
    print(f"aprs_symbol: {'PASS' if aprs_symbol_ok else 'FAIL'}")

    ble_service_ok = await run_ble_service_tests()
    print(f"ble_service: {'PASS' if ble_service_ok else 'FAIL'}")

    ble_reconnect_recovery_ok = await run_ble_reconnect_recovery_tests()
    print(f"ble_reconnect_recovery: {'PASS' if ble_reconnect_recovery_ok else 'FAIL'}")

    ble_mcapp_wave_b_ok = await run_ble_mcapp_wave_b_tests()
    print(f"ble_mcapp_wave_b: {'PASS' if ble_mcapp_wave_b_ok else 'FAIL'}")

    ble_bleak_ok = await run_ble_bleak_tests()
    print(f"ble_bleak: {'PASS' if ble_bleak_ok else 'FAIL'}")

    applink_proto_ok = await run_applink_proto_tests()
    print(f"applink_proto: {'PASS' if applink_proto_ok else 'FAIL'}")

    applink_fake_node_ok = await run_applink_fake_node_tests()
    print(f"applink_fake_node: {'PASS' if applink_fake_node_ok else 'FAIL'}")

    applink_discovery_ok = await run_applink_discovery_tests()
    print(f"applink_discovery: {'PASS' if applink_discovery_ok else 'FAIL'}")

    applink_adapter_ok = await run_applink_adapter_tests()
    print(f"applink_adapter: {'PASS' if applink_adapter_ok else 'FAIL'}")

    applink_routes_ok = await run_applink_routes_tests()
    print(f"applink_routes: {'PASS' if applink_routes_ok else 'FAIL'}")

    transport_manager_ok = await run_transport_manager_tests()
    print(f"transport_manager: {'PASS' if transport_manager_ok else 'FAIL'}")

    transport_manager_r1_ok = await run_transport_manager_r1_tests()
    print(f"transport_manager_r1: {'PASS' if transport_manager_r1_ok else 'FAIL'}")
    clock_sync_ok = await run_clock_sync_tests()
    print(f"clock_sync: {'PASS' if clock_sync_ok else 'FAIL'}")
    register_types_ok = await run_register_types_tests_async()
    print(f"register_types: {'PASS' if register_types_ok else 'FAIL'}")
    mh_register_ok = await run_mh_register_tests()
    print(f"mh_register: {'PASS' if mh_register_ok else 'FAIL'}")
    mh_ingest_ok = await run_mh_ingest_tests()
    print(f"mh_ingest: {'PASS' if mh_ingest_ok else 'FAIL'}")
    backpressure_ok = await run_backpressure_tests()
    print(f"backpressure: {'PASS' if backpressure_ok else 'FAIL'}")
    secret_redact_ok = await run_secret_redact_tests()
    print(f"secret_redact: {'PASS' if secret_redact_ok else 'FAIL'}")

    identity_ok = await run_identity_tests()
    print(f"identity: {'PASS' if identity_ok else 'FAIL'}")

    udp_ok = await run_udp_handler_tests()
    print(f"udp_handler: {'PASS' if udp_ok else 'FAIL'}")

    udp_parsing_ok = await run_udp_parsing_tests()
    print(f"udp_parsing: {'PASS' if udp_parsing_ok else 'FAIL'}")

    storage_ok = await run_storage_tests()
    print(f"storage: {'PASS' if storage_ok else 'FAIL'}")

    telemetry_reconcile_ok = run_telemetry_reconcile_tests()
    print(f"telemetry_reconcile: {'PASS' if telemetry_reconcile_ok else 'FAIL'}")

    sse_ok = await run_sse_tests()
    print(f"sse: {'PASS' if sse_ok else 'FAIL'}")

    classifier_ok = await run_classifier_tests()
    print(f"classifier: {'PASS' if classifier_ok else 'FAIL'}")

    classifier_routes_ok = await run_classifier_routes_tests()
    print(f"classifier_routes: {'PASS' if classifier_routes_ok else 'FAIL'}")

    classifier_batch_ok = await run_classifier_batch_tests()
    print(f"classifier_batch: {'PASS' if classifier_batch_ok else 'FAIL'}")

    classifier_tags_ok = await run_classifier_tags_tests()
    print(f"classifier_tags: {'PASS' if classifier_tags_ok else 'FAIL'}")

    parsing_ok = run_parsing_tests()
    print(f"parsing: {'PASS' if parsing_ok else 'FAIL'}")

    hashtag_dst_ok = run_hashtag_dst_tests()
    print(f"hashtag_dst: {'PASS' if hashtag_dst_ok else 'FAIL'}")

    dedup_ok = run_dedup_tests()
    print(f"dedup: {'PASS' if dedup_ok else 'FAIL'}")

    routing_ok = run_routing_tests()
    print(f"routing: {'PASS' if routing_ok else 'FAIL'}")

    response_ok = run_response_tests()
    print(f"response: {'PASS' if response_ok else 'FAIL'}")

    conversation_key_ok = run_conversation_key_tests()
    print(f"conversation_key: {'PASS' if conversation_key_ok else 'FAIL'}")

    query_ok = await run_query_tests()
    print(f"query: {'PASS' if query_ok else 'FAIL'}")

    migration_chain_ok = await run_migration_chain_tests()
    print(f"migration_chain: {'PASS' if migration_chain_ok else 'FAIL'}")

    telemetry_fill_ok = await run_telemetry_fill_tests()
    print(f"telemetry_fill: {'PASS' if telemetry_fill_ok else 'FAIL'}")

    telemetry_fill_service_ok = await run_telemetry_fill_service_tests()
    print(f"telemetry_fill_service: {'PASS' if telemetry_fill_service_ok else 'FAIL'}")
    telemetry_read_ok = await run_telemetry_read_tests()
    print(f"telemetry_read: {'PASS' if telemetry_read_ok else 'FAIL'}")
    telemetry_cache_ok = await run_telemetry_cache_tests()
    print(f"telemetry_cache: {'PASS' if telemetry_cache_ok else 'FAIL'}")

    linkcheck_ingest_ok = await run_linkcheck_ingest_tests()
    print(f"linkcheck_ingest: {'PASS' if linkcheck_ingest_ok else 'FAIL'}")

    ack_status_ok = await run_ack_status_tests()
    print(f"ack_status: {'PASS' if ack_status_ok else 'FAIL'}")

    store_notice_ok = await run_store_notice_tests()
    print(f"store_notice: {'PASS' if store_notice_ok else 'FAIL'}")

    ack_match_vectors_ok = await run_ack_match_vector_tests()
    print(f"ack_match_vectors: {'PASS' if ack_match_vectors_ok else 'FAIL'}")

    linkcheck_sse_ok = await run_linkcheck_sse_tests()
    print(f"linkcheck_sse: {'PASS' if linkcheck_sse_ok else 'FAIL'}")

    wire_monitor_ok = await run_wire_monitor_tests()
    print(f"wire_monitor: {'PASS' if wire_monitor_ok else 'FAIL'}")

    wire_log_ok = await run_wire_log_tests()
    print(f"wire_log: {'PASS' if wire_log_ok else 'FAIL'}")

    node_console_ok = await run_node_console_tests()
    print(f"node_console: {'PASS' if node_console_ok else 'FAIL'}")

    console_parse_ok = await run_console_parse_tests()
    print(f"console_parse: {'PASS' if console_parse_ok else 'FAIL'}")

    # New node log format (`~1`): parser, session state, masking, whole session.
    log_format_v1_ok = True
    for name, ok in (
        ("console_parse_v1", run_console_parse_v1_tests()),
        ("console_session_v1", run_console_session_v1_tests()),
        ("secret_redact_v1", run_secret_redact_v1_tests()),
        ("node_console_v1", await run_node_console_v1_tests()),
    ):
        print(f"{name}: {'PASS' if ok else 'FAIL'}")
        log_format_v1_ok = log_format_v1_ok and ok

    frame_decode_ok = await run_frame_decode_tests()
    print(f"frame_decode: {'PASS' if frame_decode_ok else 'FAIL'}")

    signal_via_ok = await run_signal_via_tests()
    print(f"signal_via: {'PASS' if signal_via_ok else 'FAIL'}")

    relayed_signal_ok = await run_relayed_signal_tests()
    print(f"relayed_signal: {'PASS' if relayed_signal_ok else 'FAIL'}")

    mheard_attribution_ok = await run_mheard_attribution_tests()
    print(f"mheard_attribution: {'PASS' if mheard_attribution_ok else 'FAIL'}")

    hey_path_ok = run_hey_path_tests()
    print(f"hey_path: {'PASS' if hey_path_ok else 'FAIL'}")

    mc5_link_ok = run_mc5_link_tests()
    mc5_store_ok = run_mc5_store_tests()
    mc5_transfer_ok = run_mc5_transfer_tests()
    mc5_proof_ok = await run_mc5_proof_tests()
    print(f"mc5_proof: {'PASS' if mc5_proof_ok else 'FAIL'}")
    mc5_service_ok = await run_mc5_service_tests()
    print(f"mc5_service: {'PASS' if mc5_service_ok else 'FAIL'}")
    mc5_send_ok = await run_mc5_send_tests()
    print(f"mc5_send: {'PASS' if mc5_send_ok else 'FAIL'}")
    mc5_send_order_ok = await run_mc5_send_order_tests()
    print(f"mc5_send_order: {'PASS' if mc5_send_order_ok else 'FAIL'}")
    mc5_send_loss_ok = await run_mc5_send_loss_tests()
    print(f"mc5_send_loss: {'PASS' if mc5_send_loss_ok else 'FAIL'}")
    mc5_send_guard_ok = await run_mc5_send_guard_tests()
    print(f"mc5_send_guard: {'PASS' if mc5_send_guard_ok else 'FAIL'}")
    mc5_raw_text_ok = await run_mc5_raw_text_tests()
    print(f"mc5_raw_text: {'PASS' if mc5_raw_text_ok else 'FAIL'}")
    mc5_routes_ok = await run_mc5_routes_tests()
    print(f"mc5_routes: {'PASS' if mc5_routes_ok else 'FAIL'}")

    connection_lifecycle_ok = await run_connection_lifecycle_tests()
    print(f"connection_lifecycle: {'PASS' if connection_lifecycle_ok else 'FAIL'}")

    uptime_ok = await run_uptime_tests()
    print(f"uptime: {'PASS' if uptime_ok else 'FAIL'}")

    delivery_rank_pin_ok = await run_delivery_rank_pin_tests()
    print(f"delivery_rank_pin: {'PASS' if delivery_rank_pin_ok else 'FAIL'}")

    uptime_gateway_ok = await run_uptime_gateway_tests()
    print(f"uptime_gateway: {'PASS' if uptime_gateway_ok else 'FAIL'}")

    group_labels_ok = run_group_labels_tests()
    print(f"group_labels: {'PASS' if group_labels_ok else 'FAIL'}")

    label_overrides_ok = await run_label_overrides_tests()
    print(f"label_overrides: {'PASS' if label_overrides_ok else 'FAIL'}")

    labels_routes_ok = await run_labels_routes_tests()
    print(f"labels_routes: {'PASS' if labels_routes_ok else 'FAIL'}")

    remote_cmd_ok = run_remote_cmd_tests()
    print(f"remote_cmd: {'PASS' if remote_cmd_ok else 'FAIL'}")

    rm_blocklist_ok = run_rm_blocklist_tests()
    print(f"rm_blocklist: {'PASS' if rm_blocklist_ok else 'FAIL'}")

    node_admin_storage_ok = await run_node_admin_storage_tests()
    print(f"node_admin_storage: {'PASS' if node_admin_storage_ok else 'FAIL'}")

    internet_feed_state_ok = await run_internet_feed_state_tests()
    print(f"internet_feed_state: {'PASS' if internet_feed_state_ok else 'FAIL'}")

    www_ingest_ok = await run_www_ingest_tests()
    print(f"www_ingest: {'PASS' if www_ingest_ok else 'FAIL'}")

    internet_feed_ok = await run_internet_feed_tests()
    print(f"internet_feed: {'PASS' if internet_feed_ok else 'FAIL'}")

    internet_feed_routes_ok = await run_internet_feed_routes_tests()
    print(f"internet_feed_routes: {'PASS' if internet_feed_routes_ok else 'FAIL'}")

    internet_feed_wiring_ok = await run_internet_feed_wiring_tests()
    print(f"internet_feed_wiring: {'PASS' if internet_feed_wiring_ok else 'FAIL'}")

    internet_positions_ok = run_internet_positions_tests()
    print(f"internet_positions: {'PASS' if internet_positions_ok else 'FAIL'}")

    rm1_suppression_ok = await run_rm1_suppression_tests()
    print(f"rm1_suppression: {'PASS' if rm1_suppression_ok else 'FAIL'}")

    node_admin_observed_ok = await run_node_admin_observed_tests()
    print(f"node_admin_observed: {'PASS' if node_admin_observed_ok else 'FAIL'}")

    node_admin_hook_ok = await run_node_admin_hook_tests()
    print(f"node_admin_hook: {'PASS' if node_admin_hook_ok else 'FAIL'}")

    node_admin_state_ok = run_node_admin_state_tests()
    print(f"node_admin_state: {'PASS' if node_admin_state_ok else 'FAIL'}")

    node_admin_service_ok = await run_node_admin_service_tests()
    print(f"node_admin_service: {'PASS' if node_admin_service_ok else 'FAIL'}")

    node_admin_routes_ok = await run_node_admin_routes_tests()
    print(f"node_admin_routes: {'PASS' if node_admin_routes_ok else 'FAIL'}")

    applink_service_ok = await run_applink_service_tests()
    print(f"applink_service: {'PASS' if applink_service_ok else 'FAIL'}")

    applink_nodes_ok = await run_applink_nodes_tests()
    print(f"applink_nodes: {'PASS' if applink_nodes_ok else 'FAIL'}")

    applink_r1_ok = await run_applink_r1_tests()
    print(f"applink_r1: {'PASS' if applink_r1_ok else 'FAIL'}")

    ble_transport_status_ok = await run_ble_transport_status_tests()
    print(f"ble_transport_status: {'PASS' if ble_transport_status_ok else 'FAIL'}")

    node_admin_wiring_ok = await run_node_admin_wiring_tests()
    print(f"node_admin_wiring: {'PASS' if node_admin_wiring_ok else 'FAIL'}")

    read_cursor_ok = await run_read_cursor_tests()
    print(f"read_cursor: {'PASS' if read_cursor_ok else 'FAIL'}")

    suppression_predicate_ok = await run_suppression_predicate_tests()
    print(f"suppression_predicate: {'PASS' if suppression_predicate_ok else 'FAIL'}")

    unread_suppression_ok = await run_unread_suppression_tests()
    print(f"unread_suppression: {'PASS' if unread_suppression_ok else 'FAIL'}")

    template_override_ok = await run_template_override_tests()
    print(f"template_override: {'PASS' if template_override_ok else 'FAIL'}")

    conv_dedup_ok = await run_conv_dedup_tests()
    print(f"conv_dedup: {'PASS' if conv_dedup_ok else 'FAIL'}")

    live_classification_ok = await run_live_classification_tests()
    print(f"live_classification: {'PASS' if live_classification_ok else 'FAIL'}")
    message_axes_ok = await run_message_axes_tests()
    print(f"message_axes: {'PASS' if message_axes_ok else 'FAIL'}")

    origin_ok = await run_origin_tests()
    print(f"origin: {'PASS' if origin_ok else 'FAIL'}")

    ingest_dedup_ok = await run_ingest_dedup_tests()
    print(f"ingest_dedup: {'PASS' if ingest_dedup_ok else 'FAIL'}")

    echo_id_fill_ok = await run_echo_id_fill_tests()
    print(f"echo_id_fill: {'PASS' if echo_id_fill_ok else 'FAIL'}")

    meteo_ok = run_meteo_tests()
    print(f"meteo: {'PASS' if meteo_ok else 'FAIL'}")

    push_ok = await run_push_tests()
    print(f"push: {'PASS' if push_ok else 'FAIL'}")

    server_imports_ok = await run_server_imports_tests()
    print(f"server_imports: {'PASS' if server_imports_ok else 'FAIL'}")

    route_table_ok = await run_route_table_tests()
    print(f"route_table: {'PASS' if route_table_ok else 'FAIL'}")
    origin_guard_ok = await run_origin_guard_tests()
    print(f"origin_guard: {'PASS' if origin_guard_ok else 'FAIL'}")
    push_bounded_read_ok = await run_push_bounded_read_tests()
    print(f"push_bounded_read: {'PASS' if push_bounded_read_ok else 'FAIL'}")
    ble_client_retry_ok = await run_ble_client_retry_tests()
    print(f"ble_client_retry: {'PASS' if ble_client_retry_ok else 'FAIL'}")
    linkcheck_guard_ok = await run_linkcheck_guard_tests()
    print(f"linkcheck_guard: {'PASS' if linkcheck_guard_ok else 'FAIL'}")
    signal_rollup_ok = await run_signal_rollup_tests()
    print(f"signal_rollup: {'PASS' if signal_rollup_ok else 'FAIL'}")
    node_admin_guard_ok = await run_node_admin_guard_tests()
    print(f"node_admin_guard: {'PASS' if node_admin_guard_ok else 'FAIL'}")
    inbound_clamp_ok = run_inbound_clamp_tests()
    print(f"inbound_clamp: {'PASS' if inbound_clamp_ok else 'FAIL'}")
    deploy_order_ok = run_deploy_order_tests()
    print(f"deploy_order: {'PASS' if deploy_order_ok else 'FAIL'}")
    deploy_slot_guard_ok = run_deploy_slot_guard_tests()
    print(f"deploy_slot_guard: {'PASS' if deploy_slot_guard_ok else 'FAIL'}")
    replay_stall_ok = run_replay_stall_tests()
    print(f"replay_stall: {'PASS' if replay_stall_ok else 'FAIL'}")
    release_tag_cleanup_ok = run_release_tag_cleanup_tests()
    print(f"release_tag_cleanup: {'PASS' if release_tag_cleanup_ok else 'FAIL'}")
    weblite_ok = run_weblite_tests()
    print(f"weblite: {'PASS' if weblite_ok else 'FAIL'}")
    timezone_ok = await run_timezone_tests()
    print(f"timezone: {'PASS' if timezone_ok else 'FAIL'}")

    blocklist_history_ok = await run_blocklist_history_tests()
    print(f"blocklist_history: {'PASS' if blocklist_history_ok else 'FAIL'}")
    mecp_ok = await run_mecp_tests()
    print(f"mecp: {'PASS' if mecp_ok else 'FAIL'}")

    push_endpoint_ok = await run_push_endpoint_tests()
    print(f"push_endpoint: {'PASS' if push_endpoint_ok else 'FAIL'}")
    page_cursor_ok = await run_page_cursor_tests()
    messages_page_frame_ok = await run_messages_page_frame_tests()
    print(f"messages_page_frame: {'PASS' if messages_page_frame_ok else 'FAIL'}")
    print(f"page_cursor: {'PASS' if page_cursor_ok else 'FAIL'}")
    w4: dict[str, bool] = {}
    for name, fn in (
        ("convkey_backfill", run_convkey_backfill_tests),
        ("telemetry_cache_stale", run_telemetry_cache_stale_tests),
        ("startup_offloop", run_startup_offloop_tests),
        ("input_bounds", run_input_bounds_tests),
        ("qrz_generation", run_qrz_generation_tests),
    ):
        w4[name] = await fn()
        print(f"{name}: {'PASS' if w4[name] else 'FAIL'}")
    w5: dict[str, bool] = {
        "keyed_summary": await run_keyed_summary_tests(),
        "station_overlay": run_station_overlay_tests(),
        "station": await run_station_tests(),
        "bootstrap_arch": run_bootstrap_arch_tests(),
        "bootstrap_preflight": run_bootstrap_preflight_tests(),
        "bootstrap_bloat": run_bootstrap_bloat_tests(),
        "bootstrap_ssh_rootonly": run_bootstrap_ssh_rootonly_tests(),
        "bootstrap_apt_conffile": run_bootstrap_apt_conffile_tests(),
        "slot_meta_atomic": run_slot_meta_atomic_tests(),
        "end_review_e1a": await run_end_review_e1a_tests(),
        "lan_origin_more": await run_lan_origin_more_tests(),
        "ssl_tunnel_restart": run_ssl_tunnel_restart_tests(),
        "check_suite_registration": run_check_suite_registration_tests(),
    }
    for name, ok in w5.items():
        print(f"{name}: {'PASS' if ok else 'FAIL'}")

    ble_protocol_ok = run_ble_protocol_tests()
    print(f"ble_protocol: {'PASS' if ble_protocol_ok else 'FAIL'}")

    ble_hydration_ok = await run_ble_hydration_tests()
    print(f"ble_hydration: {'PASS' if ble_hydration_ok else 'FAIL'}")

    update_runner_ok = run_update_runner_tests()
    print(f"update_runner: {'PASS' if update_runner_ok else 'FAIL'}")

    bootstrap_version_check_ok = run_bootstrap_version_check_tests()
    print(f"bootstrap_version_check: {'PASS' if bootstrap_version_check_ok else 'FAIL'}")

    system_converge_ok = run_system_converge_tests()
    print(f"system_converge: {'PASS' if system_converge_ok else 'FAIL'}")

    caddy_config_ok = run_caddy_config_tests()
    print(f"caddy_config: {'PASS' if caddy_config_ok else 'FAIL'}")

    bootstrap_pinning_ok = run_bootstrap_pinning_tests()
    print(f"bootstrap_pinning: {'PASS' if bootstrap_pinning_ok else 'FAIL'}")

    health_probe_ok = run_health_probe_tests()
    print(f"health_probe: {'PASS' if health_probe_ok else 'FAIL'}")

    bootstrap_network_safety_ok = run_bootstrap_network_safety_tests()
    print(f"bootstrap_network_safety: {'PASS' if bootstrap_network_safety_ok else 'FAIL'}")

    release_prep_ok = run_release_prep_tests()
    print(f"release_prep: {'PASS' if release_prep_ok else 'FAIL'}")

    bootstrap_tmpdir_ok = run_bootstrap_tmpdir_tests()
    print(f"bootstrap_tmpdir: {_bash_status(bootstrap_tmpdir_ok)}")

    bootstrap_venv_ok = run_bootstrap_venv_tests()
    print(f"bootstrap_venv: {_bash_status(bootstrap_venv_ok)}")

    release_notes_ok = run_release_notes_tests()
    print(f"release_notes: {'PASS' if release_notes_ok else 'FAIL'}")

    webapp_deploy_ok = run_webapp_deploy_tests()
    print(f"webapp_deploy: {'PASS' if webapp_deploy_ok else 'FAIL'}")

    bootstrap_ramlog_ok = run_bootstrap_ramlog_tests()
    print(f"bootstrap_ramlog: {'PASS' if bootstrap_ramlog_ok else 'FAIL'}")

    bootstrap_config_backup_ok = run_bootstrap_config_backup_tests()
    print(f"bootstrap_config_backup: {_bash_status(bootstrap_config_backup_ok)}")

    bootstrap_converge_steps_ok = run_bootstrap_converge_steps_tests()
    print(f"bootstrap_converge_steps: {'PASS' if bootstrap_converge_steps_ok else 'FAIL'}")

    bootstrap_firewall_ok = run_bootstrap_firewall_tests()
    print(f"bootstrap_firewall: {'PASS' if bootstrap_firewall_ok else 'FAIL'}")

    bootstrap_ssh_hardening_ok = run_bootstrap_ssh_hardening_tests()
    print(f"bootstrap_ssh_hardening: {'PASS' if bootstrap_ssh_hardening_ok else 'FAIL'}")

    bootstrap_port_warning_ok = run_bootstrap_port_warning_tests()
    print(f"bootstrap_port_warning: {'PASS' if bootstrap_port_warning_ok else 'FAIL'}")

    bootstrap_logdirs_ok = run_bootstrap_logdirs_tests()
    print(f"bootstrap_logdirs: {'PASS' if bootstrap_logdirs_ok else 'FAIL'}")

    bootstrap_tunnel_backup_ok = run_bootstrap_tunnel_backup_tests()
    print(f"bootstrap_tunnel_backup: {'PASS' if bootstrap_tunnel_backup_ok else 'FAIL'}")

    slot_info_ok = run_slot_info_tests()
    print(f"slot_info: {'PASS' if slot_info_ok else 'FAIL'}")

    ble_unit_template_ok = run_ble_unit_template_tests()
    print(f"ble_unit_template: {'PASS' if ble_unit_template_ok else 'FAIL'}")

    # The only suite that can be legitimately inapplicable: it drives a
    # bash-4-only installer function and macOS ships bash 3.2. It therefore
    # returns its own status label so a skip is never printed as "PASS".
    config_migration_ok, config_migration_status = run_config_migration_tests()
    print(f"config_migration: {config_migration_status}")

    handler = create_command_handler(
        router,
        None,
        "DK5EN",
        lat=48.15,
        lon=11.58,
        stat_name="TestStation",
        user_info_text="MeshCom Test Node",
    )
    router.register_protocol("commands", handler)
    commands_ok = await handler.run_all_tests()
    print(f"commands: {'PASS' if commands_ok else 'FAIL'}")

    all_ok = (
        suppression_ok
        and send_path_ok
        and stall_ok
        and stall_http_ok
        and qrz_ok
        and sse_format_ok
        and contract_parity_ok
        and dedup_contract_ok
        and box_feed_contract_ok
        and linkcheck_ok
        and linkcheck_session_ok
        and linkcheck_ingest_ok
        and ack_status_ok
        and store_notice_ok
        and ack_match_vectors_ok
        and linkcheck_sse_ok
        and wire_monitor_ok
        and wire_log_ok
        and node_console_ok
        and console_parse_ok
        and log_format_v1_ok
        and frame_decode_ok
        and aprs_symbol_ok
        and identity_ok
        and ble_service_ok
        and ble_reconnect_recovery_ok
        and ble_mcapp_wave_b_ok
        and ble_bleak_ok
        and applink_proto_ok
        and applink_fake_node_ok
        and applink_discovery_ok
        and applink_adapter_ok
        and applink_routes_ok
        and transport_manager_ok
        and transport_manager_r1_ok
        and clock_sync_ok
        and register_types_ok
        and mh_register_ok
        and mh_ingest_ok
        and backpressure_ok
        and secret_redact_ok
        and udp_ok
        and udp_parsing_ok
        and storage_ok
        and telemetry_reconcile_ok
        and sse_ok
        and classifier_ok
        and classifier_routes_ok
        and classifier_batch_ok
        and classifier_tags_ok
        and parsing_ok
        and hashtag_dst_ok
        and dedup_ok
        and routing_ok
        and response_ok
        and conversation_key_ok
        and query_ok
        and migration_chain_ok
        and telemetry_fill_ok
        and telemetry_fill_service_ok
        and telemetry_read_ok
        and telemetry_cache_ok
        and signal_via_ok
        and relayed_signal_ok
        and mheard_attribution_ok
        and hey_path_ok
        and mc5_link_ok
        and mc5_proof_ok
        and mc5_service_ok
        and mc5_routes_ok
        and mc5_send_ok
        and mc5_send_order_ok
        and mc5_send_loss_ok
        and mc5_send_guard_ok
        and mc5_raw_text_ok
        and mc5_store_ok
        and mc5_transfer_ok
        and connection_lifecycle_ok
        and uptime_ok
        and delivery_rank_pin_ok
        and uptime_gateway_ok
        and group_labels_ok
        and label_overrides_ok
        and labels_routes_ok
        and remote_cmd_ok
        and rm_blocklist_ok
        and node_admin_storage_ok
        and internet_feed_state_ok
        and www_ingest_ok
        and internet_feed_ok
        and internet_feed_routes_ok
        and internet_feed_wiring_ok
        and internet_positions_ok
        and rm1_suppression_ok
        and node_admin_observed_ok
        and node_admin_hook_ok
        and node_admin_state_ok
        and bootstrap_ramlog_ok
        and bootstrap_config_backup_ok
        and bootstrap_converge_steps_ok
        and bootstrap_firewall_ok
        and bootstrap_ssh_hardening_ok
        and bootstrap_port_warning_ok
        and bootstrap_logdirs_ok
        and bootstrap_tunnel_backup_ok
        and slot_info_ok
        and ble_unit_template_ok
        and node_admin_service_ok
        and node_admin_routes_ok
        and applink_service_ok
        and applink_nodes_ok
        and applink_r1_ok
        and ble_transport_status_ok
        and node_admin_wiring_ok
        and read_cursor_ok
        and suppression_predicate_ok
        and unread_suppression_ok
        and template_override_ok
        and conv_dedup_ok
        and live_classification_ok
        and message_axes_ok
        and origin_ok
        and ingest_dedup_ok
        and echo_id_fill_ok
        and meteo_ok
        and msg_core_ok
        and push_ok
        and server_imports_ok
        and timezone_ok
        and weblite_ok
        and route_table_ok
        and origin_guard_ok
        and push_bounded_read_ok
        and ble_client_retry_ok
        and linkcheck_guard_ok
        and signal_rollup_ok
        and node_admin_guard_ok
        and inbound_clamp_ok
        and deploy_order_ok
        and deploy_slot_guard_ok
        and replay_stall_ok
        and mecp_ok
        and push_endpoint_ok
        and page_cursor_ok
        and messages_page_frame_ok
        and all(w4.values())
        and all(w5.values())
        and release_tag_cleanup_ok
        and blocklist_history_ok
        and ble_protocol_ok
        and ble_hydration_ok
        and update_runner_ok
        and bootstrap_version_check_ok
        and system_converge_ok
        and caddy_config_ok
        and bootstrap_pinning_ok
        and health_probe_ok
        and bootstrap_network_safety_ok
        and release_prep_ok
        and bootstrap_tmpdir_ok
        and bootstrap_venv_ok
        and release_notes_ok
        and webapp_deploy_ok
        and config_migration_ok
        and commands_ok
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
