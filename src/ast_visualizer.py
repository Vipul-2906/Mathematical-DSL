import json

from parse_tree import ParseTreeNode


def to_dot(tree: ParseTreeNode) -> str:
    """Render a syntax tree to Graphviz DOT source."""
    lines = ["digraph syntax_tree {", '  node [shape=box, style="rounded"];']
    next_id = 0

    def visit(node, parent=None):
        nonlocal next_id
        node_id = next_id
        next_id += 1
        label = json.dumps(node.name, ensure_ascii=False)
        lines.append(f"  n{node_id} [label={label}];")
        if parent is not None:
            lines.append(f"  n{parent} -> n{node_id};")
        for child in node.children:
            visit(child, node_id)

    visit(tree)
    lines.append("}")
    return "\n".join(lines)
