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


@dataclass(frozen=True, slots=True)
class IfHeader:
    source: str
    line_count: int
    path: str


SourceObject = Function | IfHeader


@dataclass(frozen=True)
class _Statement:
    node: libcst.BaseStatement | libcst.BaseSmallStatement
    span: CodeRange
    blank_lines_before: int


class _Assertions(libcst.CSTVisitor):
    found = False

    def visit_Assert(self, node: libcst.Assert) -> bool:
        self.found = True
        return False

    def visit_FunctionDef(self, node: libcst.FunctionDef) -> bool:
        return False

    def visit_ClassDef(self, node: libcst.ClassDef) -> bool:
        return False


class _SourceObjects(libcst.CSTVisitor):
    def __init__(
        self,
        lines: list[str],
        positions: Mapping[libcst.CSTNode, CodeRange],
        whitespace: Mapping[libcst.CSTNode, CodeRange],
        path: str,
    ) -> None:
        self.lines = lines
        self.positions = positions
        self.whitespace = whitespace
        self.path = path
        self.objects: list[tuple[SourceObject, CodePosition]] = []

    def visit_FunctionDef(self, node: libcst.FunctionDef) -> None:
        position = self.positions[node].start
        start = CodePosition(self._start(node).line, 0)
        source = self._text(start, self.whitespace[node].end)
        blocks = self._blocks(node)
        name = unicodedata.normalize("NFKC", node.name.value)
        function = Function(name, _line_count(source), blocks, source, path=self.path)
        self.objects.append((function, position))

    def visit_If(self, node: libcst.If) -> None:
        start = self.positions[node].start
        colon = self.whitespace[node.whitespace_after_test].end
        end = CodePosition(colon.line, colon.column + 1)
        header = IfHeader(self._text(start, end), end.line - start.line + 1, self.path)
        self.objects.append((header, start))

    def _start(self, node: libcst.CSTNode) -> CodePosition:
        if isinstance(node, (libcst.FunctionDef, libcst.ClassDef)) and node.decorators:
            return self.positions[node.decorators[0]].start
        return self.positions[node].start

    def _blocks(self, node: libcst.FunctionDef) -> tuple[Block, ...]:
        statements = self._statements(node.body)
        if node.get_docstring(clean=False) is not None:
            next(statements)
        groups: list[list[_Statement]] = []
        for statement in statements:
            if not groups or statement.blank_lines_before:
                groups.append([])
            groups[-1].append(statement)
        return tuple(
            self._block(group, group[0].blank_lines_before if index else 0) for index, group in enumerate(groups)
        )

    def _statements(self, suite: libcst.BaseSuite) -> Iterator[_Statement]:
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
        for index, node in enumerate(nodes):
            position = self.positions[node]
            span = CodeRange(
                start if index == 0 else position.start,
                end if index == len(nodes) - 1 else position.end,
            )
            yield _Statement(node, span, blanks if index == 0 else 0)

    def _block(self, statements: list[_Statement], blanks: int) -> Block:
        source = self._text(statements[0].span.start, statements[-1].span.end)
        assertions = _Assertions()
        texts = []
        for statement in statements:
            node = statement.node
            node.visit(assertions)
            texts.append(self._text(self._start(node), self.positions[node].end))
        return Block(tuple(texts), _line_count(source), blanks, assertions.found, source)

    def _text(self, start: CodePosition, end: CodePosition) -> str:
        if start.line == end.line:
            return self.lines[start.line - 1][start.column : end.column]
        first = self.lines[start.line - 1][start.column :]
        middle = self.lines[start.line : end.line - 1]
        last = self.lines[end.line - 1][: end.column] if end.column else ""
        return "".join((first, *middle, last))


def _line_count(source: str) -> int:
    return len(io.StringIO(source, newline="").readlines())


def source_objects(source: str, path: str = "<string>") -> list[tuple[SourceObject, CodePosition]]:
    wrapper = MetadataWrapper(libcst.parse_module(source), unsafe_skip_copy=True)
    visitor = _SourceObjects(
        io.StringIO(source, newline="").readlines(),
        wrapper.resolve(PositionProvider),
        wrapper.resolve(WhitespaceInclusivePositionProvider),
        path,
    )
    wrapper.visit(visitor)
    return visitor.objects
