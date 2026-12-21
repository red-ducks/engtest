"""
Build immutable views of Python source using LibCST's statement boundaries.
"""

import io
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

import libcst
from libcst.metadata import (
    CodePosition,
    CodeRange,
    MetadataWrapper,
    PositionProvider,
    WhitespaceInclusivePositionProvider,
)


@dataclass(frozen=True, slots=True)
class Block:
    statements: tuple[str, ...]
    line_count: int
    blank_lines_before: int
    contains_assertion: bool
    source: str


@dataclass(frozen=True, slots=True)
class Function:
    name: str
    line_count: int
    blocks: tuple[Block, ...]
    source: str
    path: str = field(default="<string>", kw_only=True, compare=False, repr=False)
    body_line_count: int = field(default=0, kw_only=True, compare=False, repr=False)
    docstring: str | None = field(default=None, kw_only=True, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class IfHeader:
    source: str
    line_count: int
    path: str


@dataclass(frozen=True, slots=True)
class _Module:
    tree: libcst.Module
    path: str


@dataclass(frozen=True, slots=True)
class _Docstring:
    literal: libcst.SimpleString | libcst.ConcatenatedString
    opening_line: str
    closing_line: str
    name: str


@dataclass(frozen=True, slots=True)
class _Expression:
    node: libcst.IfExp | libcst.BaseComp | libcst.If | libcst.While
    path: str
    conditional_depth: int


SourceObject = Function | IfHeader | _Module | _Docstring | _Expression


@dataclass(frozen=True)
class _Statement:
    node: libcst.BaseStatement | libcst.BaseSmallStatement
    span: CodeRange
    blank_lines_before: int


class _Assertions(libcst.CSTVisitor):
    found = False

    def visit_Assert(self, node: libcst.Assert) -> bool:
        """
        Mark the statement as containing an assertion and stop descending.
        """
        self.found = True
        return False

    def visit_FunctionDef(self, node: libcst.FunctionDef) -> bool:
        """
        Leave a nested function's assertions out of the enclosing Block.
        """
        return False

    def visit_ClassDef(self, node: libcst.ClassDef) -> bool:
        """
        Leave a nested class's assertions out of the enclosing Block.
        """
        return False


class _SourceObjects(libcst.CSTVisitor):
    def __init__(
        self,
        lines: list[str],
        positions: Mapping[libcst.CSTNode, CodeRange],
        whitespace: Mapping[libcst.CSTNode, CodeRange],
        path: str,
    ) -> None:
        """
        Prepare the visitor with original source text and both position maps.
        """
        self.lines = lines
        self.positions = positions
        self.whitespace = whitespace
        self.path = path
        self.conditional_depth = 0
        self.objects: list[tuple[SourceObject, CodePosition]] = []

    def visit_Module(self, node: libcst.Module) -> None:
        """
        Locate a module docstring before visiting its definitions.
        """
        if node.body:
            self._docstring(node.body[0])

    def visit_ClassDef(self, node: libcst.ClassDef) -> None:
        """
        Locate a class docstring before visiting its members.
        """
        self._docstring(node.body)

    def _docstring(self, statement: libcst.CSTNode, name: str = "") -> str | None:
        """
        Follow only the first statement to a leading string expression.
        """
        while isinstance(statement, (libcst.BaseSuite, libcst.SimpleStatementLine)):
            statement = statement.body[0]
        if not isinstance(statement, libcst.Expr):
            return None
        literal = statement.value
        if not isinstance(literal, (libcst.SimpleString, libcst.ConcatenatedString)):
            return None
        value = literal.evaluated_value
        if not isinstance(value, str):
            return None
        span = self.positions[literal]
        docstring = _Docstring(literal, self.lines[span.start.line - 1], self.lines[span.end.line - 1], name)
        self.objects.append((docstring, span.start))
        return value

    def visit_FunctionDef(self, node: libcst.FunctionDef) -> None:
        """
        Capture a lint source view and its location before visiting nested definitions.
        """
        position = self.positions[node].start
        start = CodePosition(self._start(node).line, 0)
        source = self._text(start, self.whitespace[node].end)
        name = unicodedata.normalize("NFKC", node.name.value)
        docstring = self._docstring(node.body, name)
        statements = list(self._statements(node.body))
        if docstring is not None:
            statements = statements[1:]
        function = Function(
            name,
            _line_count(source),
            self._blocks(statements),
            source,
            path=self.path,
            docstring=docstring,
            body_line_count=self._body_line_count(statements),
        )
        self.objects.append((function, position))

    def on_visit(self, node: libcst.CSTNode) -> bool:
        """
        Record expressions before dispatching to the node-specific visitor.
        """
        if isinstance(node, (libcst.IfExp, libcst.BaseComp, libcst.If, libcst.While)):
            expression = _Expression(node, self.path, self.conditional_depth)
            self.objects.append((expression, self.positions[node].start))
        if isinstance(node, libcst.IfExp):
            self.conditional_depth += 1
        return super().on_visit(node)

    def leave_IfExp(self, original_node: libcst.IfExp) -> None:
        """
        Restore the enclosing depth before visiting siblings.
        """
        self.conditional_depth -= 1

    def visit_If(self, node: libcst.If) -> None:
        """
        Capture an if or elif header and its source location.
        """
        start = self.positions[node].start
        colon = self.whitespace[node.whitespace_after_test].end
        end = CodePosition(colon.line, colon.column + 1)
        header = IfHeader(self._text(start, end), end.line - start.line + 1, self.path)
        self.objects.append((header, start))

    def _start(self, node: libcst.CSTNode) -> CodePosition:
        """
        Use the first decorator as the start of a decorated declaration.
        """
        if isinstance(node, (libcst.FunctionDef, libcst.ClassDef)) and node.decorators:
            return self.positions[node.decorators[0]].start
        return self.positions[node].start

    def _body_line_count(self, statements: list[_Statement]) -> int:
        """
        Measure the span of the statements without surrounding comments or blank lines.
        """
        if not statements:
            return 0
        first = self._start(statements[0].node)
        last = self.positions[statements[-1].node].end
        return last.line - first.line + 1

    def _blocks(self, statements: list[_Statement]) -> tuple[Block, ...]:
        """
        Group immediate non-docstring statements by their surrounding blank lines.
        """
        groups: list[list[_Statement]] = []
        for statement in statements:
            if not groups or statement.blank_lines_before:
                groups.append([])
            groups[-1].append(statement)
        return tuple(
            self._block(group, group[0].blank_lines_before if index else 0) for index, group in enumerate(groups)
        )

    def _statements(self, suite: libcst.BaseSuite) -> Iterator[_Statement]:
        """
        Yield immediate statements with source spans and intervening blank lines.
        """
        if isinstance(suite, libcst.SimpleStatementSuite):
            yield from self._small_statements(suite.body, self.positions[suite].start, self.whitespace[suite].end, 0)
            return

        assert isinstance(suite, libcst.IndentedBlock)
        for statement in suite.body:
            position = self._start(statement)
            whitespace = self.whitespace[statement]
            leading = self.lines[whitespace.start.line - 1 : position.line - 1]
            blanks = sum(not line.strip() for line in leading)
            start_line = next(
                (line_number for line_number, line in enumerate(leading, whitespace.start.line) if line.strip()),
                position.line,
            )
            start = CodePosition(start_line, 0)
            if isinstance(statement, libcst.SimpleStatementLine):
                yield from self._small_statements(statement.body, start, whitespace.end, blanks)
            else:
                yield _Statement(statement, CodeRange(start, whitespace.end), blanks)

    def _small_statements(
        self,
        nodes: Sequence[libcst.BaseSmallStatement],
        start: CodePosition,
        end: CodePosition,
        blanks: int,
    ) -> Iterator[_Statement]:
        """
        Give semicolon-separated statements individual spans and assign surrounding trivia.
        """
        for index, node in enumerate(nodes):
            position = self.positions[node]
            span = CodeRange(
                start if index == 0 else position.start,
                end if index == len(nodes) - 1 else position.end,
            )
            yield _Statement(node, span, blanks if index == 0 else 0)

    def _block(self, statements: list[_Statement], blanks: int) -> Block:
        """
        Build a Block from statement fragments with scope-local assertion detection.
        """
        source = self._text(statements[0].span.start, statements[-1].span.end)
        assertions = _Assertions()
        texts = []
        for statement in statements:
            node = statement.node
            node.visit(assertions)
            texts.append(self._text(self._start(node), self.positions[node].end))
        return Block(tuple(texts), _line_count(source), blanks, assertions.found, source)

    def _text(self, start: CodePosition, end: CodePosition) -> str:
        """
        Slice the original source by positions without normalizing line endings.
        """
        if start.line == end.line:
            return self.lines[start.line - 1][start.column : end.column]
        first = self.lines[start.line - 1][start.column :]
        middle = self.lines[start.line : end.line - 1]
        last = self.lines[end.line - 1][: end.column] if end.column else ""
        return "".join((first, *middle, last))


def is_indented(source: str) -> bool:
    """
    Check the first line's effective indentation after any form feed.
    """
    indent = source[: len(source) - len(source.lstrip(" \t\f"))]
    return bool(indent.rpartition("\f")[2])


def _line_count(source: str) -> int:
    """
    Count physical source lines with or without a trailing newline.
    """
    return len(io.StringIO(source, newline="").readlines())


def source_objects(source: str, path: str = "<string>") -> list[tuple[SourceObject, CodePosition]]:
    """
    Collect immutable views of the supported Python source objects.
    """
    wrapper = MetadataWrapper(libcst.parse_module(source), unsafe_skip_copy=True)
    visitor = _SourceObjects(
        io.StringIO(source, newline="").readlines(),
        wrapper.resolve(PositionProvider),
        wrapper.resolve(WhitespaceInclusivePositionProvider),
        path,
    )
    wrapper.visit(visitor)
    return [(_Module(wrapper.module, path), CodePosition(1, 0)), *visitor.objects]
