"""
Lint rules for engtest's own suite.
"""

from engtest.lint import Function, rule

# These scenarios alternate actions with checks of intermediate state.
_INTERLEAVED_TESTS = {
    "test_an_incomplete_full_run_leaves_no_trustworthy_baseline",
    "test_coverage_displays_saved_branches_after_source_changes",
    "test_coverage_reads_line_only_runs",
    "test_coverage_reports_saved_line_and_branch_percentages",
    "test_coverage_uses_the_latest_run_even_when_partial",
    "test_explicit_target_and_all_bypass_affected_selection",
    "test_reported_seed_replays_execution_order",
    "test_snapshot_identifies_both_paths_of_a_rename_and_a_deletion",
    "test_symlinked_test_records_its_source_scope",
}

# These checks read prepared fixtures directly or verify an exception in its handler.
_DIRECT_CHECKS = {
    "test_file_parameter",
    "test_loads_local_json_and_explicit_shared_data",
    "test_loads_text_bytes_csv_and_toml",
    "test_snapshot_requires_the_git_working_tree_root",
    "test_tempdir_rejects_invalid_sources",
}


@rule
def arrange_act_assert(function: Function) -> None:
    """
    Require three test blocks separated by one blank line each.
    """
    if (
        not function.name.startswith("test_")
        or function.name in _INTERLEAVED_TESTS
        or function.name in _DIRECT_CHECKS
    ):
        return

    block_count = len(function.blocks)
    assert block_count == 3
    before_act = function.blocks[1].blank_lines_before
    assert before_act == 1
    before_assert = function.blocks[2].blank_lines_before
    assert before_assert == 1
    assert function.blocks[2].contains_assertion
