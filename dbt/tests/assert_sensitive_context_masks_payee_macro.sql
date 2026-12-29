-- Exercises DQ's helper sensitive_context_masks_payee (alias-level flag; masks anything not
-- org/government, NULL included).
select * from (
    values
        ({{ sensitive_context_masks_payee('true', "'organization'") }}, false),
        ({{ sensitive_context_masks_payee('true', "'government'") }}, false),
        ({{ sensitive_context_masks_payee('true', "'individual'") }}, true),
        ({{ sensitive_context_masks_payee('true', "'unknown'") }}, true),
        ({{ sensitive_context_masks_payee('true', 'cast(null as text)') }}, true),
        ({{ sensitive_context_masks_payee('false', "'unknown'") }}, false),
        ({{ sensitive_context_masks_payee('cast(null as boolean)', "'unknown'") }}, false)
) as v (actual, expected)
where actual is distinct from expected
