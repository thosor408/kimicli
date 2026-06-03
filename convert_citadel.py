#!/usr/bin/env python3
import re, sys

def tokenize(text):
    tokens = []
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        m = re.match(r'^:::([\w_]+)\{([^}]*)\}:::$', stripped)
        if m:
            tokens.append(('self', m.group(1), m.group(2))); i += 1; continue
        m = re.match(r'^```(.*)$', stripped)
        if m:
            rest = m.group(1).strip()
            lang = re.sub(r'\s*nodeId="[^"]*"', '', rest).strip().strip('"')
            if lang.lower() in ('plain text', 'plaintext', '"plain text"'): lang = ''
            tokens.append(('fence_open', lang, '')); i += 1
            code_lines = []
            while i < len(lines):
                cl = lines[i]
                if cl.strip() == '```':
                    tokens.append(('code_content', '\n'.join(code_lines), ''))
                    tokens.append(('fence_close', '', '')); i += 1; break
                if re.match(r'^\s*:::.*\{.*\}', cl): i += 1; continue
                code_lines.append(cl); i += 1
            else:
                tokens.append(('code_content', '\n'.join(code_lines), ''))
            continue
        m = re.match(r'^:::([\w_]+)\{([^}]*)\}$', stripped)
        if m:
            tokens.append(('open', m.group(1), m.group(2))); i += 1; continue
        if stripped == ':::':
            tokens.append(('close', '', '')); i += 1; continue
        if stripped == '':
            tokens.append(('blank', '', '')); i += 1; continue
        tokens.append(('text', stripped, '')); i += 1
    return tokens

def tokens_to_md(tokens):
    output = []
    i = 0; n = len(tokens)
    stack = []
    table_rows = []; current_row = []; current_cell = []
    in_table = False; in_table_row = False; in_table_cell = False
    list_stack = []; in_list_item = False; list_item_lines = []
    in_blockquote = False
    pending_heading_level = None; pending_title = False

    def get_attr(attrs_str, key):
        m = re.search(rf'{key}=(\d+|"[^"]*")', attrs_str)
        return m.group(1).strip('"') if m else None

    def inline_process(text):
        return re.sub(r':\[link\]\{href="([^"]*)"[^}]*\}([^\[]*)\[/link\]',
                      lambda m2: f"[{m2.group(2)}]({m2.group(1)})", text)

    def flush_cell():
        nonlocal current_cell
        if in_table_cell:
            current_row.append(inline_process(' '.join(current_cell).strip()))
        current_cell = []

    def flush_row():
        nonlocal current_row, in_table_row
        if current_row: table_rows.append(current_row[:])
        current_row = []; in_table_row = False

    def flush_table():
        nonlocal in_table
        if not table_rows: in_table = False; return
        max_cols = max(len(r) for r in table_rows)
        md_rows = []
        for r in table_rows:
            while len(r) < max_cols: r.append('')
            md_rows.append('| ' + ' | '.join(r) + ' |')
        sep = '| ' + ' | '.join(['---'] * max_cols) + ' |'
        output.extend(['', md_rows[0], sep] + md_rows[1:] + [''])
        table_rows.clear(); in_table = False

    def flush_list_item():
        nonlocal in_list_item, list_item_lines
        if not in_list_item: return
        content = inline_process(' '.join(list_item_lines).strip())
        if list_stack:
            lt = list_stack[-1]; indent = '  ' * (len(list_stack) - 1)
            if lt['type'] == 'bullet': output.append(f"{indent}- {content}")
            else: output.append(f"{indent}{lt['counter']}. {content}"); lt['counter'] += 1
        list_item_lines = []; in_list_item = False

    def add_text(text):
        text = inline_process(text)
        if in_table_cell: current_cell.append(text)
        elif in_list_item: list_item_lines.append(text)
        elif in_blockquote: output.append(f'> {text}')
        else: output.append(text)

    NOISE = ('文档标题：','文档ID：','内容长度：','===','文档内容：','⚠️','升级地址：',
             '安装命令：','npm i','mtskills','extraCookies','🔐','[sso-strategy]',
             'CitadelMD 内容','CitadelMD 长度','✅ 转换完成')

    while i < n:
        tok_type, tok_val, tok_extra = tokens[i]
        if tok_type == 'text' and any(tok_val.startswith(p) for p in NOISE):
            i += 1; continue
        if tok_type == 'self':
            if tok_val == 'horizontal_rule':
                flush_list_item(); output.extend(['', '---', ''])
            i += 1; continue
        if tok_type == 'fence_open':
            flush_list_item(); output.append(f'```{tok_val}'); i += 1
            if i < n and tokens[i][0] == 'code_content': output.append(tokens[i][1]); i += 1
            if i < n and tokens[i][0] == 'fence_close': output.extend(['```', '']); i += 1
            continue
        if tok_type == 'open':
            tag = tok_val; attrs = tok_extra
            if tag == 'title': pending_title = True; stack.append({'tag': tag})
            elif tag == 'heading':
                flush_list_item()
                level = int(get_attr(attrs, 'level') or '2')
                pending_heading_level = level; stack.append({'tag': tag, 'level': level})
            elif tag == 'paragraph': stack.append({'tag': tag})
            elif tag == 'bullet_list':
                flush_list_item(); list_stack.append({'type': 'bullet', 'counter': 1}); stack.append({'tag': tag})
            elif tag == 'ordered_list':
                flush_list_item(); list_stack.append({'type': 'ordered', 'counter': 1}); stack.append({'tag': tag})
            elif tag == 'list_item':
                flush_list_item(); in_list_item = True; list_item_lines = []; stack.append({'tag': tag})
            elif tag == 'blockquote':
                flush_list_item(); in_blockquote = True; stack.append({'tag': tag})
            elif tag == 'table':
                flush_list_item(); in_table = True; table_rows.clear(); current_row.clear(); current_cell.clear(); stack.append({'tag': tag})
            elif tag == 'table_row':
                if in_table_row: flush_cell(); flush_row()
                in_table_row = True; current_row.clear(); current_cell.clear(); stack.append({'tag': tag})
            elif tag in ('table_header', 'table_cell'):
                in_table_cell = True; current_cell.clear(); stack.append({'tag': tag})
            else: stack.append({'tag': tag})
            i += 1; continue
        if tok_type == 'close':
            if not stack: i += 1; continue
            top = stack.pop(); tag = top.get('tag', '')
            if tag == 'title': pending_title = False
            elif tag == 'heading': pending_heading_level = None
            elif tag == 'list_item': flush_list_item()
            elif tag in ('bullet_list', 'ordered_list'):
                flush_list_item()
                if list_stack: list_stack.pop()
                if not list_stack: output.append('')
            elif tag == 'blockquote': in_blockquote = False; output.append('')
            elif tag in ('table_header', 'table_cell'): flush_cell(); in_table_cell = False
            elif tag == 'table_row': flush_cell(); flush_row(); in_table_row = False
            elif tag == 'table':
                if in_table_row: flush_cell(); flush_row()
                flush_table()
            i += 1; continue
        if tok_type == 'text':
            text = tok_val
            if pending_heading_level is not None:
                output.extend(['', '#' * pending_heading_level + ' ' + inline_process(text), ''])
                pending_heading_level = None
            elif pending_title:
                output.extend([f'# {inline_process(text)}', '']); pending_title = False
            else: add_text(text)
            i += 1; continue
        if tok_type == 'blank':
            if not (in_list_item or in_table_cell or in_table_row or in_table): output.append('')
            i += 1; continue
        i += 1

    flush_list_item()
    if in_table:
        if in_table_row: flush_cell(); flush_row()
        flush_table()

    result = re.sub(r'\n{3,}', '\n\n', '\n'.join(output)).strip()
    lines_out = result.split('\n')
    h1 = [i for i, l in enumerate(lines_out) if re.match(r'^#{1,2} ', l)]
    if len(h1) >= 2:
        t1 = re.sub(r'[`*\s]', '', lines_out[h1[0]])
        t2 = re.sub(r'[`*\s]', '', lines_out[h1[1]])
        if t1 == t2:
            end = h1[0] + 1
            while end < len(lines_out) and not lines_out[end].strip(): end += 1
            result = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines_out[end:])).strip()
    return result + '\n'

def strip_cli_header(text):
    for idx, line in enumerate(text.split('\n')):
        s = line.strip()
        if s.startswith(':::') or re.match(r'^#{1,6} ', s):
            return '\n'.join(text.split('\n')[idx:])
    return text

def convert_file(inp, out):
    with open(inp, 'r', encoding='utf-8') as f: content = f.read()
    content = strip_cli_header(content)
    md = tokens_to_md(tokenize(content))
    with open(out, 'w', encoding='utf-8') as f: f.write(md)
    print(f'✅ {out}')

if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(1)
    convert_file(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else sys.argv[1])
