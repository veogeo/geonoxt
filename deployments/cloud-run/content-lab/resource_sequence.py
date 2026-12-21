"""PostgreSQL ResourceBase sequence checks and explicit, guarded repair."""
import re


class SequenceDriftError(RuntimeError):
    """The next generated ID could collide with an existing resource."""


def quoted_identifier(connection, name):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*(\.[A-Za-z_][A-Za-z_0-9]*)?", name):
        raise ValueError("Unexpected PostgreSQL identifier")
    return ".".join(connection.ops.quote_name(part) for part in name.split("."))


def validate_sequence_state(state):
    if state["increment"] != 1 or state["cache"] != 1 or state["cycle"]:
        raise RuntimeError("Resource sequence must increment by 1, use cache 1 and not cycle")
    next_id = state["last"] + (1 if state["called"] else 0)
    if state["maximum"] is not None and next_id <= state["maximum"]:
        raise SequenceDriftError(
            f'Resource sequence drift: next={next_id}, maximum={state["maximum"]}. '
            'Investigate the writer before running the explicit repair.'
        )
    return state


def read_sequence_state(connection, table="base_resourcebase"):
    table_sql = quoted_identifier(connection, table)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
        sequence = cursor.fetchone()[0]
        if not sequence:
            raise RuntimeError("Resource table has no owned ID sequence")
        sequence_sql = quoted_identifier(connection, sequence)
        cursor.execute("SELECT seqincrement, seqcache, seqcycle FROM pg_sequence WHERE seqrelid = %s::regclass", [sequence])
        settings = cursor.fetchone()
        if not settings:
            raise RuntimeError("Resource sequence metadata is unavailable")
        cursor.execute("SELECT MAX(id) FROM " + table_sql)
        maximum = cursor.fetchone()[0]
        cursor.execute("SELECT last_value, is_called FROM " + sequence_sql)
        last, called = cursor.fetchone()
    return dict(sequence=sequence, maximum=maximum, last=last, called=called,
                increment=settings[0], cache=settings[1], cycle=settings[2])


def check_resource_sequence(connection, table="base_resourcebase"):
    return validate_sequence_state(read_sequence_state(connection, table))


def repair_resource_sequence(connection, table="base_resourcebase"):
    """Explicit maintenance only. PostgreSQL setval is not rolled back on failure."""
    from django.db import transaction

    table_sql = quoted_identifier(connection, table)
    with transaction.atomic(using=connection.alias):
        with connection.cursor() as cursor:
            # Normal INSERTs take ROW EXCLUSIVE. Fail immediately if writers are active.
            cursor.execute("LOCK TABLE " + table_sql + " IN SHARE ROW EXCLUSIVE MODE NOWAIT")
            state = read_sequence_state(connection, table)
            try:
                validate_sequence_state(state)
                return {"changed": False, **state}
            except SequenceDriftError:
                # Never lower the sequence. Unsupported sequence settings fail above.
                cursor.execute("SELECT setval(%s::regclass, %s, true)", [state["sequence"], state["maximum"]])
        repaired = check_resource_sequence(connection, table)
        return {"changed": True, **repaired}
