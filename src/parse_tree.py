from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ParseTreeNode:
    name: str
    children: tuple["ParseTreeNode", ...] = ()

    def __str__(self):
        lines = [self.name]

        def visit(node, prefix):
            for index, child in enumerate(node.children):
                last = index == len(node.children) - 1
                lines.append(f"{prefix}{'└── ' if last else '├── '}{child.name}")
                visit(child, prefix + ("    " if last else "│   "))

        visit(self, "")
        return "\n".join(lines)

    def to_dict(self):
        return {"name": self.name, "children": [child.to_dict() for child in self.children]}
