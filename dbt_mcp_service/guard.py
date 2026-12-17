"""Validate a PostgreSQL SELECT before dbt sees any Jinja."""

import re
from secrets import token_hex

from pglast import ast, parse_sql
from pglast.stream import RawStream
from pglast.visitors import Visitor

from .exports import MODELS

NODES = frozenset(
    [
        "RawStmt",
        "SelectStmt",
        "WithClause",
        "CommonTableExpr",
        "RangeVar",
        "RangeSubselect",
        "JoinExpr",
        "Alias",
        "ResTarget",
        "ColumnRef",
        "A_Star",
        "A_Const",
        "String",
        "Integer",
        "Float",
        "Boolean",
        "A_Expr",
        "BoolExpr",
        "NullTest",
        "BooleanTest",
        "CaseExpr",
        "CaseWhen",
        "CoalesceExpr",
        "MinMaxExpr",
        "TypeCast",
        "TypeName",
        "FuncCall",
        "SortBy",
        "WindowDef",
        "SubLink",
        "GroupingSet",
        "SQLValueFunction",
    ]
)
FUNCTIONS = frozenset(
    [
        "abs",
        "avg",
        "btrim",
        "ceil",
        "ceiling",
        "char_length",
        "concat",
        "concat_ws",
        "count",
        "date_part",
        "date_trunc",
        "dense_rank",
        "extract",
        "first_value",
        "floor",
        "lag",
        "last_value",
        "lead",
        "left",
        "length",
        "lower",
        "ltrim",
        "max",
        "min",
        "ntile",
        "percent_rank",
        "percentile_cont",
        "percentile_disc",
        "position",
        "rank",
        "replace",
        "right",
        "round",
        "row_number",
        "rtrim",
        "sign",
        "split_part",
        "sqrt",
        "stddev",
        "stddev_pop",
        "string_agg",
        "string_to_table",
        "substr",
        "substring",
        "sum",
        "to_char",
        "upper",
        "variance",
        "bool_and",
        "bool_or",
    ]
)
TYPES = frozenset(
    [
        "text",
        "varchar",
        "int2",
        "int4",
        "int8",
        "numeric",
        "float4",
        "float8",
        "bool",
        "date",
        "timestamp",
        "timestamptz",
        "interval",
    ]
)
OPERATORS = frozenset(
    [
        "=",
        "<>",
        "<",
        ">",
        "<=",
        ">=",
        "+",
        "-",
        "*",
        "/",
        "%",
        "||",
        "~~",
        "!~~",
        "~~*",
        "!~~*",
    ]
)
REF = re.compile(r"""\{\{\s*ref\(\s*(['"])([a-z_][a-z_0-9]*)\1\s*\)\s*\}\}""")


def _allowed(parts, names):
    path = [part.sval for part in parts]
    return path[:-1] in ([], ["pg_catalog"]) and path[-1] in names


class _ReadOnly(Visitor):
    def __init__(self):
        self.tables = []
        self.ctes = {}

    def visit(self, ancestors, node):
        if type(node).__name__ not in NODES:
            raise ValueError(f"Unsupported SQL construct: {type(node).__name__}")
        if isinstance(node, ast.CommonTableExpr):
            if node.ctename in MODELS:
                raise ValueError("Use a CTE name distinct from a dbt model.")
            # A CTE name outside its scope must never resolve to a real table.
            name = self.ctes.setdefault(node.ctename, "cte_" + token_hex(12))
            node.ctename = name
        elif isinstance(node, ast.RangeVar):
            self.tables.append(node)
        elif isinstance(node, ast.WithClause) and node.recursive:
            raise ValueError("Recursive queries are disabled.")
        elif isinstance(node, ast.FuncCall) and not _allowed(node.funcname, FUNCTIONS):
            raise ValueError("Unsupported function: " + node.funcname[-1].sval)
        elif isinstance(node, ast.TypeName) and not _allowed(node.names, TYPES):
            raise ValueError("Unsupported cast type.")
        elif (
            isinstance(node, ast.A_Expr)
            and node.name
            and not _allowed(node.name, OPERATORS)
        ):
            raise ValueError("Unsupported operator.")
        elif isinstance(node, ast.SortBy) and node.useOp:
            raise ValueError("Custom sort operators are disabled.")


def compile_select(query: str) -> str:
    if len(query) > 16000 or "\x00" in query:
        raise ValueError("Invalid query or over 16,000 characters.")
    statements = parse_sql(REF.sub(r"\2", query))
    if len(statements) != 1 or not isinstance(statements[0].stmt, ast.SelectStmt):
        raise ValueError("Provide one read-only SELECT or WITH query.")
    guard = _ReadOnly()
    guard(statements)
    refs = {}
    for table in guard.tables:
        name = table.relname
        if table.catalogname or table.schemaname not in (None, "analytics"):
            raise ValueError("Only dbt analytics models are available.")
        if name in MODELS:
            marker = "model_" + token_hex(12)
            refs[marker] = "{{ ref('" + name + "') }}"
            table.schemaname = None
            table.relname = marker
        elif name in guard.ctes and not table.schemaname:
            table.relname = guard.ctes[name]
            if not table.alias:
                table.alias = ast.Alias(aliasname=name)
        else:
            raise ValueError("Unknown model. Use list to discover dbt models.")
    if not refs:
        raise ValueError("Reference at least one dbt model.")
    # Render the validated AST only. Insert trusted dbt refs after template checks.
    rendered = RawStream()(statements)
    if "{" in rendered or "}" in rendered:
        raise ValueError("Only simple dbt ref() templates are supported.")
    for marker, ref in refs.items():
        rendered = rendered.replace(marker, ref)
    return rendered
