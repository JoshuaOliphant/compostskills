"""The NOTICE an installed remix carries: each source it was made from, with its license and
copyright line, in the shape of compost's own `render_notice`."""

from compostskills import license
from compostskills.sources import Source

MIT_PERMISSION = """\
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""


def _where(source: Source) -> str:
    if source.repo is None:
        return f"a local folder ({source.license})"
    at = f", from version {source.version[:12]}" if source.version else ""
    return f"https://github.com/{source.repo} ({source.license}){at}"


def render(sources: list[Source]) -> str:
    lines = [
        "This skill is made from other people's skills, reworked. Each source below keeps its",
        "license; their copyright notices apply to the parts of this skill derived from them.",
        "",
    ]
    for source in sources:
        lines.append(f"- {source.name}: {_where(source)}")
        lines.append(f"  {source.copyright or 'No copyright line was found.'}")
    if any(license.is_mit(source.license) for source in sources):
        lines += [
            "",
            "The MIT License that those marked MIT carry, under their copyright lines above:",
            "",
            MIT_PERMISSION,
        ]
    return "\n".join(lines) + "\n"
