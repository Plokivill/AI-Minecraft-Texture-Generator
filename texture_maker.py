import os
import re
import sys
import json
import tkinter as tk
from tkinter import messagebox, scrolledtext
from PIL import Image

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PACK_DIR = os.path.join(BASE_DIR, "My_AI_ResourcePack")
TEXTURES_DIR = os.path.join(PACK_DIR, "output_16x16")
PREVIEW_DIR = os.path.join(PACK_DIR, "preview_256x256")

CATEGORY_MAP = {
    "item": "item",
    "items": "item",
    "block": "block",
    "blocks": "block",
    "mob": "entity",
    "mobs": "entity",
    "entity": "entity",
    "gui": "gui",
    "ui": "gui",
    "particle": "particle",
    "particles": "particle",
    "painting": "painting",
    "paintings": "painting",
}

TRANSPARENT_TOKENS = {"none", "null", "empty", "transparent", "0", "-", "."}

AI_PROMPT_TEXT = """Сгенерируй пиксель-арт текстуры для Minecraft в компактном матричном формате.
Объекты: [ВПИШИ СЮДА, НАПРИМЕР: item ruby_sword, block magic_ore]

СТРОГИЕ ПРАВИЛА ФОРМАТА:
1. Никакого лишнего текста, пояснений и markdown-рамок (```).
2. Каждый объект начинай со строки: BREAK категория имя_файла
   Категории: item, block, entity, gui, particle.
   Для разносторонних блоков используй суффиксы: _top, _bottom, _side, _front, _back.
3. Далее блок PALETTE: задай словарь цветов (1 буква или цифра = #RRGGBB или #RRGGBBAA). Символ 0 всегда прозрачный (NONE).
4. Далее блок MATRIX: строго 16 строк по 16 символов через пробел (для анимации 4 кадра — 64 строки по 16 символов).
5. Для UV-развертки моба (64x64): первая строка BREAK uv entity/имя 64x64, затем PALETTE, затем MATRIX с секциями PART X Y W H перед каждой деталью.

ПРИМЕР ВЫВОДА (СОБЛЮДАЙ ТОЧНО ТАК):
BREAK item mini_gem
PALETTE
0 = NONE
A = #FF2A55
B = #FF8FA3
MATRIX
0 0 A A 0
0 A B A 0
0 A A A 0
0 0 A 0 0"""


def setup_dirs():
    os.makedirs(TEXTURES_DIR, exist_ok=True)
    os.makedirs(PREVIEW_DIR, exist_ok=True)


def sanitize_filename(name: str) -> str:
    name = name.lower().strip()
    if name.endswith(".png"):
        name = name[:-4]
    name = re.sub(r"[^a-z0-9_\-]", "_", name)
    return re.sub(r"_+", "_", name).strip("_") or "unnamed_texture"


def sanitize_category(cat: str) -> str:
    cat_clean = cat.lower().strip()
    if cat_clean in CATEGORY_MAP:
        return CATEGORY_MAP[cat_clean]
    cat_clean = re.sub(r"[^a-z0-9_\-/]", "_", cat_clean)
    return re.sub(r"_+", "_", cat_clean).strip("_/") or "misc"


def parse_color(token: str):
    clean = token.strip().strip(",;\"'()[]{}")
    if not clean:
        return None
    if clean.lower() in TRANSPARENT_TOKENS:
        return (0, 0, 0, 0)

    hex_part = clean[1:] if clean.startswith("#") else clean

    if re.fullmatch(r"[0-9a-fA-F]{6}", hex_part):
        r = int(hex_part[0:2], 16)
        g = int(hex_part[2:4], 16)
        b = int(hex_part[4:6], 16)
        return (r, g, b, 255)

    if re.fullmatch(r"[0-9a-fA-F]{8}", hex_part):
        r = int(hex_part[0:2], 16)
        g = int(hex_part[2:4], 16)
        b = int(hex_part[4:6], 16)
        a = int(hex_part[6:8], 16)
        return (r, g, b, a)

    return None


def tokenize_line(line: str) -> list:
    cleaned = re.sub(r"[,;\"'\(\)\[\]\{\}]", " ", line)
    return [tok for tok in cleaned.split() if tok.strip()]


def expand_palette_if_present(body_lines: list) -> list:
    palette = {}
    mode = None
    has_palette_syntax = False
    expanded_lines = []

    for line in body_lines:
        stripped = line.strip()
        upper = stripped.upper()

        if upper == "PALETTE":
            mode = "PALETTE"
            has_palette_syntax = True
            continue
        elif upper == "MATRIX":
            mode = "MATRIX"
            has_palette_syntax = True
            continue

        if mode == "PALETTE":
            if "=" in stripped:
                key, val = [part.strip() for part in stripped.split("=", 1)]
                if key:
                    palette[key] = val
            continue
        elif mode == "MATRIX":
            if not stripped:
                continue
            if upper.startswith("PART "):
                expanded_lines.append(line)
            else:
                tokens = tokenize_line(line)
                replaced = [palette.get(tok, tok) for tok in tokens]
                expanded_lines.append(" ".join(replaced))
            continue

        expanded_lines.append(line)

    return expanded_lines if has_palette_syntax else body_lines


def save_texture_and_extras(img: Image.Image, category: str, filename: str, resolver, log_func):
    cat_dir = os.path.join(TEXTURES_DIR, *category.split("/"))
    os.makedirs(cat_dir, exist_ok=True)

    raw_path = os.path.join(cat_dir, f"{filename}.png")
    final_path = resolver.resolve_path(raw_path)

    if final_path is None:
        log_func(f"[-] Пропущено: {category}/{filename}.png")
        return

    img.save(final_path, format="PNG")
    saved_stem = os.path.splitext(os.path.basename(final_path))[0]
    rel_saved = os.path.relpath(final_path, BASE_DIR)
    log_func(f"[+] Сохранено: {rel_saved} ({img.width}x{img.height})")

    max_side = max(img.width, img.height)
    scale = max(1, round(256 / max_side))
    preview_img = img.resize((img.width * scale, img.height * scale), resample=Image.Resampling.NEAREST)

    preview_cat_dir = os.path.join(PREVIEW_DIR, *category.split("/"))
    os.makedirs(preview_cat_dir, exist_ok=True)
    preview_img.save(os.path.join(preview_cat_dir, f"{saved_stem}.png"), format="PNG")

    if img.height > img.width and (img.height % img.width == 0):
        frames = img.height // img.width
        mcmeta_path = final_path + ".mcmeta"
        with open(mcmeta_path, "w", encoding="utf-8") as f:
            json.dump({"animation": {"frametime": 2}}, f, indent=2)
        log_func(f"    -> Анимация ({frames} кадр.): {os.path.basename(mcmeta_path)}")


def process_uv_block(header_tokens: list, body_lines: list, block_num: int, resolver, log_func):
    category = "entity"
    filename = f"uv_texture_{block_num}"
    canvas_w, canvas_h = 64, 64

    for tok in header_tokens[1:]:
        dim_match = re.fullmatch(r"(\d+)[xXхХ](\d+)", tok)
        if dim_match:
            canvas_w = int(dim_match.group(1))
            canvas_h = int(dim_match.group(2))
        elif "/" in tok:
            cat_part, name_part = tok.split("/", 1)
            category = sanitize_category(cat_part)
            filename = sanitize_filename(name_part)
        elif tok.lower() in CATEGORY_MAP:
            category = sanitize_category(tok)
        else:
            filename = sanitize_filename(tok)

    if canvas_w <= 0 or canvas_h <= 0:
        log_func(f"[Ошибка в UV-блоке #{block_num}]: Некорректный размер холста {canvas_w}x{canvas_h}.")
        return

    body_lines = expand_palette_if_present(body_lines)
    parts = []
    current_part = None

    for line_idx, raw_line in enumerate(body_lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        if stripped.upper().startswith("PART "):
            if current_part is not None:
                parts.append(current_part)
            part_tokens = tokenize_line(stripped)
            if len(part_tokens) != 5:
                log_func(f"[Ошибка в UV #{block_num} ({filename}), стр {line_idx}]: Формат PART <X> <Y> <W> <H>")
                return
            try:
                px, py, pw, ph = map(int, part_tokens[1:5])
            except ValueError:
                log_func(f"[Ошибка в UV #{block_num} ({filename}), стр {line_idx}]: Нужны целые числа в PART.")
                return

            if pw <= 0 or ph <= 0:
                log_func(f"[Ошибка в UV #{block_num} ({filename}), стр {line_idx}]: Размеры PART должны быть > 0.")
                return

            current_part = {"x": px, "y": py, "w": pw, "h": ph, "start_line": line_idx, "tokens": []}
        else:
            if current_part is None:
                log_func(f"[Ошибка в UV #{block_num} ({filename}), стр {line_idx}]: Пиксели до заголовка PART.")
                return
            for col_idx, tok in enumerate(tokenize_line(stripped), start=1):
                current_part["tokens"].append((tok, line_idx, col_idx))

    if current_part is not None:
        parts.append(current_part)

    if not parts:
        log_func(f"[Ошибка в UV #{block_num} ({filename})]: Не найдено ни одной секции PART.")
        return

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

    for p_idx, part in enumerate(parts, start=1):
        expected_count = part["w"] * part["h"]
        actual_count = len(part["tokens"])
        if actual_count != expected_count:
            log_func(
                f"[Ошибка в UV #{block_num} ({filename}), PART #{p_idx}]: "
                f"Ожидалось {expected_count} пикс., получено {actual_count}."
            )
            return

        part_img = Image.new("RGBA", (part["w"], part["h"]), (0, 0, 0, 0))
        pixels = []
        for tok, l_num, c_num in part["tokens"]:
            rgba = parse_color(tok)
            if rgba is None:
                log_func(f"[Ошибка в UV #{block_num}, стр {l_num}, стлб {c_num}]: Некорректный цвет '{tok}'.")
                return
            pixels.append(rgba)

        part_img.putdata(pixels)
        canvas.paste(part_img, (part["x"], part["y"]))

    save_texture_and_extras(canvas, category, filename, resolver, log_func)


def process_grid_block(header_tokens: list, body_lines: list, block_num: int, resolver, log_func):
    if not header_tokens:
        category = "misc"
        filename = f"texture_{block_num}"
    elif len(header_tokens) == 1:
        if "/" in header_tokens[0]:
            cat_part, name_part = header_tokens[0].split("/", 1)
            category = sanitize_category(cat_part)
            filename = sanitize_filename(name_part)
        else:
            category = "misc"
            filename = sanitize_filename(header_tokens[0])
    else:
        category = sanitize_category(header_tokens[0])
        filename = sanitize_filename(header_tokens[1])



    body_lines = expand_palette_if_present(body_lines)
    grid_rows = []
    expected_width = None

    for line_idx, raw_line in enumerate(body_lines, start=1):
        tokens = tokenize_line(raw_line)
        if not tokens:
            continue

        if expected_width is None:
            expected_width = len(tokens)
        elif len(tokens) != expected_width:
            log_func(
                f"[Ошибка в блоке #{block_num} ({category}/{filename}), стр {line_idx}]: "
                f"Ожидалось {expected_width} пикс., найдено {len(tokens)}."
            )
            return

        row_colors = []
        for col_idx, tok in enumerate(tokens, start=1):
            rgba = parse_color(tok)
            if rgba is None:
                log_func(f"[Ошибка в блоке #{block_num}, стр {line_idx}, стлб {col_idx}]: Некорректный цвет '{tok}'.")
                return
            row_colors.append(rgba)

        grid_rows.append(row_colors)

    if not grid_rows or expected_width is None:
        log_func(f"[Предупреждение]: Блок #{block_num} ({category}/{filename}) пуст и пропущен.")
        return

    img = Image.new("RGBA", (expected_width, len(grid_rows)))
    img.putdata([px for row in grid_rows for px in row])
    save_texture_and_extras(img, category, filename, resolver, log_func)


def parse_and_execute(raw_text: str, resolver, log_func):
    fence = chr(96) * 3
    cleaned_lines = [line for line in raw_text.splitlines() if not line.strip().startswith(fence)]

    blocks = []
    current_header = []
    current_body = []
    has_explicit_break = False

    for line in cleaned_lines:
        stripped = line.strip()
        if re.match(r"^BREAK(\s|$)", stripped, re.IGNORECASE):
            if has_explicit_break or current_body:
                blocks.append((current_header, current_body))
            has_explicit_break = True
            current_header = tokenize_line(stripped[5:].strip())
            current_body = []
        else:
            current_body.append(line)

    if has_explicit_break or any(l.strip() for l in current_body):
        blocks.append((current_header, current_body))

    if not blocks:
        log_func("[!] Не найдено данных для обработки.")
        return

    log_func(f"\n--- Начинаю обработку (найдено блоков: {len(blocks)}) ---")

    for idx, (header_tokens, body_lines) in enumerate(blocks, start=1):
        if header_tokens and header_tokens[0].lower() == "uv":
            process_uv_block(header_tokens, body_lines, idx, resolver, log_func)
        else:
            process_grid_block(header_tokens, body_lines, idx, resolver, log_func)

    log_func("--- Обработка партии завершена ---\n")


class GuiDuplicateResolver:
    def __init__(self, parent):
        self.parent = parent
        self.batch_policy = None

    def resolve_path(self, target_path: str):
        if not os.path.exists(target_path):
            return target_path

        if self.batch_policy == "overwrite_all":
            return target_path
        if self.batch_policy == "skip_all":
            return None
        if self.batch_policy == "index_all":
            return self._get_indexed_path(target_path)

        rel_path = os.path.relpath(target_path, BASE_DIR)
        choice = self._ask_dialog(rel_path)

        if choice == "overwrite":
            return target_path
        if choice == "index":
            return self._get_indexed_path(target_path)
        if choice == "skip":
            return None
        if choice == "overwrite_all":
            self.batch_policy = "overwrite_all"
            return target_path
        if choice == "index_all":
            self.batch_policy = "index_all"
            return self._get_indexed_path(target_path)
        if choice == "skip_all":
            self.batch_policy = "skip_all"
            return None
        return None

    def _ask_dialog(self, rel_path: str) -> str:
        dialog = tk.Toplevel(self.parent)
        dialog.title("Файл уже существует")
        dialog.geometry("430x210")
        dialog.resizable(False, False)
        dialog.transient(self.parent)
        dialog.grab_set()

        result = {"action": "skip"}
        apply_all_var = tk.BooleanVar(value=False)

        tk.Label(
            dialog,
            text=f"Файл уже существует:\n{rel_path}\n\nЧто сделать с этой текстурой?",
            justify="left",
            padx=15,
            pady=12,
            font=("Segoe UI", 10),
        ).pack(anchor="w")

        tk.Checkbutton(
            dialog,
            text="Применить выбор ко всем дубликатам в этой партии",
            variable=apply_all_var,
            padx=15,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        btn_frame = tk.Frame(dialog, pady=15)
        btn_frame.pack(fill="x", padx=15)

        def set_choice(base_action):
            suffix = "_all" if apply_all_var.get() else ""
            result["action"] = base_action + suffix
            dialog.destroy()

        tk.Button(btn_frame, text="Перезаписать", width=13, command=lambda: set_choice("overwrite")).pack(side="left", padx=4)
        tk.Button(btn_frame, text="Копия (_1, _2)", width=14, command=lambda: set_choice("index")).pack(side="left", padx=4)
        tk.Button(btn_frame, text="Пропустить", width=12, command=lambda: set_choice("skip")).pack(side="left", padx=4)

        self.parent.wait_window(dialog)
        return result["action"]

    @staticmethod
    def _get_indexed_path(target_path: str) -> str:
        directory, filename = os.path.split(target_path)
        stem, ext = os.path.splitext(filename)
        idx = 1
        while True:
            candidate = os.path.join(directory, f"{stem}_{idx}{ext}")
            if not os.path.exists(candidate):
                return candidate
            idx += 1


class TextureMakerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("MC Texture Maker — Генератор текстур из ИИ")
        self.root.geometry("920x680")
        self.root.minsize(780, 560)

        setup_dirs()
        self._build_ui()

    def _build_ui(self):
        top_frame = tk.LabelFrame(
            self.root,
            text="1. Промпт для нейросети (Gemini, DeepSeek, ChatGPT)",
            padx=10,
            pady=8,
            font=("Segoe UI", 9, "bold"),
        )
        top_frame.pack(fill="x", padx=12, pady=(10, 5))

        prompt_row = tk.Frame(top_frame)
        prompt_row.pack(fill="x")

        self.prompt_box = scrolledtext.ScrolledText(prompt_row, height=7, font=("Consolas", 9), wrap="word")
        self.prompt_box.insert("1.0", AI_PROMPT_TEXT)
        self.prompt_box.pack(side="left", fill="x", expand=True)

        btn_col = tk.Frame(prompt_row, padx=8)
        btn_col.pack(side="right", fill="y")

        self.copy_btn = tk.Button(
            btn_col,
            text="Скопировать\nпромпт",
            width=16,
            height=3,
            bg="#2b7de9",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.copy_prompt,
        )
        self.copy_btn.pack(pady=(0, 6))

        tk.Button(
            btn_col,
            text="Сбросить\nтекст промпта",
            width=16,
            height=2,
            font=("Segoe UI", 8),
            command=self.reset_prompt,
        ).pack()

        mid_frame = tk.LabelFrame(
            self.root,
            text="2. Вставьте сюда ответ от нейросети (PALETTE + MATRIX или HEX)",
            padx=10,
            pady=8,
            font=("Segoe UI", 9, "bold"),
        )
        mid_frame.pack(fill="both", expand=True, padx=12, pady=5)

        toolbar = tk.Frame(mid_frame)
        toolbar.pack(fill="x", pady=(0, 6))

        tk.Button(toolbar, text="Вставить из буфера обмена", command=self.paste_from_clipboard, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        tk.Button(toolbar, text="Очистить поле", command=self.clear_input, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        tk.Button(toolbar, text="Открыть папку с текстурами", command=self.open_output_folder, font=("Segoe UI", 9)).pack(side="right")

        tk.Button(
            toolbar,
            text="▶ СГЕНЕРИРОВАТЬ ТЕКСТУРЫ",
            bg="#28a745",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            command=self.run_generation,
        ).pack(side="right", padx=(0, 10))

        self.input_box = scrolledtext.ScrolledText(mid_frame, height=12, font=("Consolas", 10), wrap="none")
        self.input_box.pack(fill="both", expand=True)

        bot_frame = tk.LabelFrame(self.root, text="3. Журнал работы", padx=10, pady=6, font=("Segoe UI", 9, "bold"))
        bot_frame.pack(fill="x", padx=12, pady=(5, 10))

        self.log_box = scrolledtext.ScrolledText(bot_frame, height=7, font=("Consolas", 9), state="disabled", bg="#f7f7f7")
        self.log_box.pack(fill="x")

        self.log(f"Готово к работе. Папка сохранения: {PACK_DIR}")

    def log(self, message: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    def copy_prompt(self):
        text = self.prompt_box.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.copy_btn.configure(text="Скопировано! ✓", bg="#1e7e34")
        self.root.after(1500, lambda: self.copy_btn.configure(text="Скопировать\nпромпт", bg="#2b7de9"))

    def reset_prompt(self):
        self.prompt_box.delete("1.0", "end")
        self.prompt_box.insert("1.0", AI_PROMPT_TEXT)

    def paste_from_clipboard(self):
        try:
            clip = self.root.clipboard_get()
            self.input_box.delete("1.0", "end")
            self.input_box.insert("1.0", clip)
        except tk.TclError:
            messagebox.showwarning("Буфер пуст", "В буфере обмена нет текста.")

    def clear_input(self):
        self.input_box.delete("1.0", "end")

    def open_output_folder(self):
        setup_dirs()
        os.startfile(PACK_DIR)

    def run_generation(self):
        raw_text = self.input_box.get("1.0", "end-1c")
        if not raw_text.strip():
            messagebox.showinfo("Нет данных", "Вставьте ответ нейросети в поле №2.")
            return

        resolver = GuiDuplicateResolver(self.root)
        parse_and_execute(raw_text, resolver, self.log)


if __name__ == "__main__":
    root = tk.Tk()
    app = TextureMakerApp(root)
    root.mainloop()