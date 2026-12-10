# action_recorder — правила работы

- Общение с пользователем — по-русски.
- Сначала обсуждаем, потом вносим изменения.
- Коммит, push, сборка и удаление файлов — только по отдельной команде.
- Не менять старый проект `first_project\project` без отдельной просьбы.
- Новый код писать по PEP8.
- Тесты — stdlib `unittest`, синтетические данные.
- Секреты, пароли, PIN, сертификаты и реальные документы в git не попадают.
- Для записи действий использовать Playwright.
- Главный результат — ZIP, по которому можно собрать автоматизацию.

## Карта

| Путь | Что |
|---|---|
| `docs/ЗАДАНИЕ.md` | постановка задачи |
| `docs/АРХИТЕКТУРА.md` | принятые решения, схема `scenario.json`, CLI, границы MVP |
| `README.md` | краткое описание и быстрый старт |
| `start.bat` | запуск окна записи двойным щелчком |
| `build_exe.bat` | сборка одного `dist\action_recorder.exe` |
| `tools\exe_entry.py` | точка входа для exe без относительных импортов |
| `src/action_recorder/` | пакет: `cli.py`, `browser.py`, `session.py`, `states.py`, `normalize.py`, `builder.py`, `steps_md.py`, `pack.py`, `selectors.py`, `config.py`, `capture/`, `js/` |
| `tests/` | тесты `unittest`, синтетические данные |

## Окружение

```powershell
.\.venv\Scripts\python.exe -m action_recorder check-browser
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```
