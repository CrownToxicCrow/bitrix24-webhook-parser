import requests
import re
import customtkinter as ctk
import threading
import time
import csv
import os

ctk.set_appearance_mode("dark")

app = ctk.CTk()
app.geometry("960x860") # Немного увеличили высоту для поля токена
app.title("GitHub Bitrix Parser & Checker")
app.configure(fg_color="#141414")

search_is_running = False
start_time = 0
seen_webhooks = set()

def log(text, tag=None):
    app.after(0, lambda: _insert_log(text, tag))

def _insert_log(text, tag=None):
    if tag:
        log_box.insert("end", text + "\n", tag)
    else:
        log_box.insert("end", text + "\n")
    log_box.see("end")

def save_to_csv(webhook, scopes):
    file_name = "valid_webhooks.csv"
    file_exists = os.path.isfile(file_name)
    
    try:
        with open(file_name, mode="a", newline="", encoding="cp1251", errors="replace") as f:
            if not file_exists:
                f.write("sep=;\n")
            writer = csv.writer(f, delimiter=";")
            if not file_exists:
                writer.writerow(["Дата проверки", "Вебхук", "Доступы (Scopes)"])
            
            current_date = time.strftime("%d.%m %H:%M")
            writer.writerow([current_date, webhook, scopes])
    except Exception as e:
        log(f"[ERROR] Ошибка при сохранении в CSV: {e}")

def open_results_file():
    file_name = "valid_webhooks.csv"
    if os.path.exists(file_name):
        log("[INFO] Открываю файл результатов...")
        os.startfile(file_name)
    else:
        log("[INFO] Файл результатов еще не создан. Найдите хотя бы один живой вебхук!")

def update_timer_and_status(checked_files, unique_found, current_ext=""):
    if not search_is_running:
        return
    elapsed = int(time.time() - start_time)
    time_str = f"{elapsed // 60:02d}:{elapsed % 60:02d}"
    
    status_text = f"Поиск... [{time_str}]"
    if current_ext:
        status_text += f" | Расширение: {current_ext}"
    status_text += f" | Проверено файлов: {checked_files} | Найдено уникальных: {unique_found}"
    
    search_button.configure(text=status_text)
    app.after(500, lambda: update_timer_and_status(checked_files, unique_found, current_ext))

def network_search_worker(base_query, mode_selection, token):
    global search_is_running, start_time, seen_webhooks
    
    # Используем токен, переданный из интерфейса
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.text-match+json"
    }
    url = "https://api.github.com/search/code"
    
    if mode_selection == "Все файлы подряд":
        extensions = ["php", "js", "json", "py", "sh"]
        log("[INFO] Запущен поиск по ВСЕМ типам файлов.")
    else:
        extensions = [mode_selection.replace(".", "")]
        log(f"[INFO] Запущен целевой поиск только по файлам {mode_selection}")
    
    checked_files_count = 0
    pattern = re.compile(r"https?://[A-Za-z0-9\-]+\.bitrix24\.ru/rest/\d+/[A-Za-z0-9]+/?")
    bad_words = ["your-domain", "your_domain", "your-portal", "PORTAL_NAME", "example", "company", "test.bitrix24.ru"]

    for ext in extensions:
        if not search_is_running:
            break
            
        page = 1
        per_page = 100
        full_query = f"{base_query} extension:{ext}"
        
        log(f"=======================================")
        log(f"[ФАЗА] Сканирование расширения: .{ext}")
        log(f"=======================================")
        
        app.after(0, lambda c=checked_files_count, u=len(seen_webhooks), e=ext: update_timer_and_status(c, u, e))

        while search_is_running:
            log(f"[.{ext}] Страница {page}: Запрос списка файлов...")
            params = {"q": full_query, "per_page": per_page, "page": page}

            try:
                response = requests.get(url, headers=headers, params=params, timeout=15)

                if response.status_code == 401:
                    log("[ERROR] Ошибка авторизации! Проверьте правильность введенного GitHub токена.")
                    break
                elif response.status_code == 403:
                    log("[LIMIT] Лимит запросов GitHub API исчерпан. Переходим дальше или ждем...")
                    break 
                elif response.status_code != 200:
                    log(f"[ERROR] Ошибка GitHub API: {response.status_code}")
                    break

                data = response.json()
                items = data.get("items", [])

                if not items:
                    log(f"[INFO] Файлы .{ext} на этой странице закончились.")
                    break

                for item in items:
                    if not search_is_running:
                        break
                        
                    repo = item["repository"]["full_name"]
                    file_path = item["path"]
                    raw_url = item["html_url"].replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/")

                    try:
                        file_response = requests.get(raw_url, timeout=7)
                        checked_files_count += 1
                        
                        app.after(0, lambda c=checked_files_count, u=len(seen_webhooks), e=ext: update_timer_and_status(c, u, e))

                        if file_response.status_code != 200:
                            continue

                        matches = pattern.findall(file_response.text)

                        for match in matches:
                            if any(word.lower() in match.lower() for word in bad_words):
                                continue
                            if match in seen_webhooks:
                                continue
                            
                            seen_webhooks.add(match)

                            log("--------------------------------")
                            log(f"🔗 Webhook: {match}")
                            log(f"📦 Repo: {repo}")
                            log(f"📄 File: {file_path}")

                    except Exception:
                        checked_files_count += 1
                        pass 

                page += 1
                if page > 10:
                    log(f"[LIMIT] Достигнут лимит 1000 результатов для .{ext}.")
                    break

                time.sleep(2)

            except Exception as e:
                log(f"[ERROR] Ошибка сети на расширении .{ext}: {e}")
                break

    elapsed_final = int(time.time() - start_time)
    log("================================")
    log(f"[INFO] Поиск завершен за {elapsed_final // 60} мин {elapsed_final % 60} сек.")
    log(f"Всего уникальных вебхуков в базе: {len(seen_webhooks)}")
    
    search_is_running = False
    app.after(0, lambda: search_button.configure(text="Найти", state="normal"))
    app.after(0, lambda: stop_button.configure(state="disabled", fg_color="#2b2b2b"))
    app.after(0, lambda: check_button.configure(
        state="normal" if seen_webhooks else "disabled",
        fg_color="#1e5128" if seen_webhooks else "#2b2b2b"
    ))

def start_search_thread():
    global search_is_running, start_time, seen_webhooks
    if search_is_running:
        return
        
    token = token_entry.get().strip()
    query = query_entry.get().strip()
    
    if not token:
        log("[INFO] Ошибка: Сначала введите свой GitHub Токен в верхнее поле!")
        return
    if not query:
        log("[INFO] Ошибка: Введите поисковый запрос!")
        return

    seen_webhooks.clear() 

    search_is_running = True
    start_time = time.time()
    
    search_button.configure(state="disabled", text="Запуск...")
    stop_button.configure(state="normal", fg_color="#721c24")
    check_button.configure(state="disabled", fg_color="#2b2b2b")
    
    selected_mode = ext_dropdown.get()
    
    # Передаем считанный токен в рабочий поток поиска
    threading.Thread(target=network_search_worker, args=(query, selected_mode, token), daemon=True).start()

def stop_search():
    global search_is_running
    if search_is_running:
        search_is_running = False
        log("[INFO] Останавливаю поиск...")

def network_checker_worker():
    if not seen_webhooks:
        log("Нет вебхуков для проверки!")
        return

    log("================================")
    log(f"[INFO] Запуск проверки статуса для {len(seen_webhooks)} вебхуков...")
    
    search_button.configure(state="disabled")
    check_button.configure(state="disabled", text="Проверяем...")
    
    working_count = 0
    show_only_working = filter_checkbox.get()

    for idx, webhook in enumerate(seen_webhooks, 1):
        scope_url = webhook.rstrip("/") + "/scope"
        
        if not show_only_working:
            log(f"[{idx}/{len(seen_webhooks)}] Проверяем: {webhook}")
        
        try:
            response = requests.get(scope_url, timeout=7)
            try:
                data = response.json()
            except:
                data = {}

            if response.status_code == 200 and "result" in data:
                status = "[+] WORKING"
                scopes = ", ".join(data["result"])
                
                log(f"[{idx}/{len(seen_webhooks)}] Живой вебхук: {webhook}", tag="success")
                log(f"   Статус: {status}", tag="success")
                log(f"   Доступы (Scopes): {scopes}", tag="success")
                if not show_only_working:
                    log("--------------------------------")
                
                save_to_csv(webhook, scopes)
                working_count += 1
                continue 
            else:
                status = "[-] NOT_WORKING"
                scopes = data.get("error", "UNKNOWN")

        except Exception as e:
            status = "[!] ERROR"
            scopes = str(e)

        if show_only_working:
            continue

        log(f"   Статус: {status}")
        log(f"   Доступы (Scopes): {scopes}")
        log("--------------------------------")

    log("================================")
    log(f"[INFO] Проверка завершена! Живых вебхуков найдено: {working_count} из {len(seen_webhooks)}")
    log(f"[INFO] Живые результаты автоматически сохранены в файл: valid_webhooks.csv")
    
    search_button.configure(state="normal")
    check_button.configure(state="normal", text="Проверить статус", fg_color="#1e5128")

def start_check_thread():
    threading.Thread(target=network_checker_worker, daemon=True).start()


# --- Интерфейс ---

def show_help_window():
    # Создаем дочернее окно поверх главного
    help_win = ctk.CTkToplevel(app)
    help_win.title("Инструкция пользователя")
    help_win.geometry("550x450")
    help_win.configure(fg_color="#141414")
    
    # Делаем так, чтобы окно открывалось поверх всех окон
    help_win.after(100, lambda: help_win.focus_force())
    help_win.resizable(False, False)
    
    # Заголовок внутри окна
    title_label = ctk.CTkLabel(
        help_win, text="Как пользоваться парсером", 
        font=("Segoe UI", 16, "bold"), text_color="#ffffff"
    )
    title_label.pack(pady=(20, 10))
    
    # Текст инструкции
    help_text = (
        "1. Получите GitHub Token:\n"
        "   Зайдите в настройки вашего GitHub аккаунта:\n"
        "   Settings -> Developer Settings -> Personal Access Tokens -> Tokens (classic).\n"
        "   Сгенерируйте новый токен, выдав ему галочку 'repo' или 'public_repo'.\n\n"
        "2. Настройка поиска:\n"
        "   - Вставьте полученный токен в самое верхнее поле программы.\n"
        "   - Введите поисковый запрос (по умолчанию: bitrix24.ru/rest).\n"
        "   - Выберите тип файлов в выпадающем списке (или оставьте все подряд).\n\n"
        "3. Сбор и проверка данных:\n"
        "   - Нажмите 'Найти'. Программа начнет обходить репозитории и выводить\n"
        "     найденные уникальные совпадения в лог.\n"
        "   - По окончании поиска нажмите 'Проверить статус'. Утилита протестирует\n"
        "     каждый вебхук на доступность и определит его права (Scopes).\n\n"
        "4. Результаты:\n"
        "   - Все рабочие вебхуки автоматически сохраняются в файл 'valid_webhooks.csv'\n"
        "     в папке с программой.\n"
        "   - Нажмите кнопку 'Открыть CSV', чтобы сразу просмотреть базу в Excel.\n"
    )
    
    # Текстовый блок для инструкции
    text_box = ctk.CTkTextbox(
        help_win, width=500, height=300, font=("Segoe UI", 12),
        fg_color="#1c1c1c", border_color="#333333", border_width=1, text_color="#cccccc"
    )
    text_box.pack(pady=10, padx=20)
    text_box.insert("0.0", help_text)
    text_box.configure(state="disabled") # Запрещаем редактирование текста
    
    # Кнопка закрытия
    close_btn = ctk.CTkButton(
        help_win, text="Понятно", width=120, height=32,
        fg_color="#262626", hover_color="#363636", text_color="#ffffff",
        command=help_win.destroy
    )
    close_btn.pack(pady=(5, 15))

# Панель для ввода токена (самый верх приложения)
token_frame = ctk.CTkFrame(app, fg_color="transparent")
token_frame.pack(pady=(15, 5))

token_label = ctk.CTkLabel(token_frame, text="GitHub Token:", font=("Segoe UI", 12), text_color="#aaaaaa")
token_label.pack(side="left", padx=5)

token_entry = ctk.CTkEntry(
    token_frame, width=565, height=35, fg_color="#1c1c1c", border_color="#333333", text_color="#e0e0e0",
    placeholder_text="Вставьте сюда ваш GitHub Classic Token (personal_access_token)..."
)
token_entry.pack(side="left", padx=5)

# Фрейм для ввода запроса и выбора расширения
top_frame = ctk.CTkFrame(app, fg_color="transparent")
top_frame.pack(pady=5)

query_entry = ctk.CTkEntry(
    top_frame, width=500, height=35, fg_color="#1c1c1c", border_color="#333333", text_color="#e0e0e0"
)
query_entry.pack(side="left", padx=5)
query_entry.insert(0, "bitrix24.ru/rest")

ext_dropdown = ctk.CTkOptionMenu(
    top_frame, width=140, height=35,
    values=["Все файлы подряд", ".php", ".js", ".json", ".py", ".sh"],
    fg_color="#262626", button_color="#333333", button_hover_color="#444444",
    dropdown_fg_color="#1c1c1c", dropdown_hover_color="#2b2b2b", text_color="#ffffff"
)
ext_dropdown.pack(side="left", padx=5)
ext_dropdown.set("Все файлы подряд")

buttons_frame = ctk.CTkFrame(app, fg_color="transparent")
buttons_frame.pack(pady=5)

search_button = ctk.CTkButton(
    buttons_frame, text="Найти", width=220, height=35, font=("Segoe UI", 13, "bold"),
    fg_color="#1f538d", hover_color="#143963"
)
search_button.pack(side="left", padx=6)
search_button.configure(command=start_search_thread)

stop_button = ctk.CTkButton(
    buttons_frame, text="Остановить", width=120, height=35, font=("Segoe UI", 13),
    fg_color="#2b2b2b", hover_color="#5a1818", text_color="#f8d7da", state="disabled", command=stop_search
)
stop_button.pack(side="left", padx=6)

check_button = ctk.CTkButton(
    buttons_frame, text="Проверить статус", width=160, height=35, font=("Segoe UI", 13),
    fg_color="#2b2b2b", hover_color="#14351d", text_color="#d4edda", state="disabled", command=start_check_thread
)
check_button.pack(side="left", padx=6)

open_file_button = ctk.CTkButton(
    buttons_frame, text="Открыть CSV", width=140, height=35, font=("Segoe UI", 13),
    fg_color="#262626", hover_color="#363636", border_color="#3c3c3c", border_width=1,
    text_color="#ffffff", command=open_results_file
)
open_file_button.pack(side="left", padx=6)

# Кнопка помощи рядом с остальными кнопками
help_button = ctk.CTkButton(
    buttons_frame, text="Помощь ❓", width=100, height=35, font=("Segoe UI", 13),
    fg_color="#262626", hover_color="#3c3c3c", border_color="#3c3c3c", border_width=1,
    text_color="#ffffff", command=show_help_window
)
help_button.pack(side="left", padx=6)

filter_checkbox = ctk.CTkCheckBox(
    app, 
    text="Показывать в логе ТОЛЬКО живые вебхуки (WORKING)", 
    font=("Segoe UI", 12),
    text_color="#a8ffb2",
    fg_color="#1e5128", 
    hover_color="#14351d"
)
filter_checkbox.pack(pady=10)

log_box = ctk.CTkTextbox(
    app, width=930, height=520, font=("Consolas", 14), 
    fg_color="#0d0d0d", border_color="#262626", border_width=1,
    text_color="#8a9a86", 
    activate_scrollbars=True
)
log_box.pack(pady=10, padx=15)

log_box.tag_config("success", foreground="#107c10") 
log_box._textbox.tag_config("success", foreground="#39ff14") 

log("[INFO] Приложение готово. Введите ваш GitHub токен и поисковый запрос!")

app.mainloop()