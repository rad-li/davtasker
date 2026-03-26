"""
Скрипт для вывода задач из Nextcloud CalDAV на сегодня или завтра.
Использование:
    python tasks.py today - задачи на сегодня
    python tasks.py tomorrow - задачи на завтра
"""

import os
import sys
from datetime import datetime, timedelta
from caldav import DAVClient
from dotenv import load_dotenv
import pytz
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.units import cm

# Загружаем переменные из файла .env
load_dotenv()

CALDAV_URL = os.getenv('CALDAV_URL', '')
CALDAV_USERNAME = os.getenv('CALDAV_USERNAME', '')
CALDAV_PASSWORD = os.getenv('CALDAV_PASSWORD', '')
TIMEZONE = os.getenv('TIMEZONE', 'Europe/Moscow')


def get_caldav_client():
    """Создание клиента для подключения к CalDAV серверу."""
    try:
        client = DAVClient(
            url=CALDAV_URL,
            username=CALDAV_USERNAME,
            password=CALDAV_PASSWORD
        )
        return client
    except Exception as e:
        print(f"Ошибка подключения к CalDAV: {e}")
        sys.exit(1)


def get_task_lists(client):
    """Получение всех списков задач."""
    try:
        principal = client.principal()
        calendars = principal.calendars()
        # Фильтруем только задачи (VTODO)
        task_lists = [cal for cal in calendars if 'VTODO' in str(cal.get_supported_components())]
        return task_lists
    except Exception as e:
        print(f"Ошибка получения списков задач: {e}")
        return []


def get_tasks_for_date(task_lists, target_date):
    """Получение задач на указанную дату."""
    tasks = []
    target_date_str = target_date.strftime('%Y%m%d')

    # Часовой пояс
    tz = pytz.timezone(TIMEZONE)

    for task_list in task_lists:
        try:
            # Получаем все задачи из списка
            all_tasks = task_list.todos()

            for task in all_tasks:
                task_data = task.icalendar_component

                # Проверяем дату выполнения (DUE) или дату начала (DTSTART)
                due_date = None
                start_date = None

                if 'DUE' in task_data:
                    due_date = task_data['DUE'].dt
                if 'DTSTART' in task_data:
                    start_date = task_data['DTSTART'].dt

                # Конвертируем все datetime в Moscow time
                if start_date and hasattr(start_date, 'tzinfo'):
                    if start_date.tzinfo is None:
                        # Без часового пояса - считаем локальным, добавляем timezone
                        start_date = tz.localize(start_date)
                    else:
                        # С часовым поясом - конвертируем в указанный timezone
                        start_date = start_date.astimezone(tz)

                if due_date and hasattr(due_date, 'tzinfo'):
                    if due_date.tzinfo is None:
                        due_date = tz.localize(due_date)
                    else:
                        due_date = due_date.astimezone(tz)

                # Используем дату начала или дату выполнения для фильтрации
                filter_date = start_date or due_date

                if filter_date:
                    # Приводим дату к строковому формату для сравнения
                    if hasattr(filter_date, 'date'):
                        filter_date_str = filter_date.date().strftime('%Y%m%d')
                    else:
                        filter_date_str = filter_date.strftime('%Y%m%d')

                    if filter_date_str == target_date_str:
                        # Форматируем время начала для отображения (уже в Moscow time)
                        start_time_str = ''
                        if start_date and hasattr(start_date, 'time'):
                            start_time_str = start_date.time().strftime('%H:%M')

                        task_info = {
                            'summary': str(task_data.get('SUMMARY', 'Без названия')),
                            'description': str(task_data.get('DESCRIPTION', '')),
                            'status': str(task_data.get('STATUS', 'NEEDS-ACTION')),
                            'priority': str(task_data.get('PRIORITY', '')),
                            'completed': 'COMPLETED' in task_data.get('STATUS', ''),
                            'task_obj': task,
                            'start_time': start_time_str,
                            'start_date_obj': start_date  # Для сортировки
                        }
                        tasks.append(task_info)
        except Exception as e:
            print(f"Ошибка чтения задач из списка: {e}")
            continue

    # Сортируем задачи по времени начала (без времени идут первыми)
    tasks.sort(key=lambda x: (
        x['start_date_obj'] is None,  # Без времени - в начало
        x['start_date_obj'] if x['start_date_obj'] else datetime.min
    ))

    return tasks


def generate_pdf(tasks, date_label, filename=None):
    """Генерация PDF файла со списком задач."""
    if not tasks:
        print("\nНет задач для экспорта в PDF.")
        return None

    # Определяем имя файла
    if not filename:
        date_str = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"tasks_{date_str}.pdf"

    try:
        # Создаем PDF документ
        doc = SimpleDocTemplate(
            filename,
            pagesize=A4,
            rightMargin=2*cm,
            leftMargin=2*cm,
            topMargin=2*cm,
            bottomMargin=2*cm
        )

        # Регистрируем шрифт для русского языка.
        # Проверяем наличие шрифтов в системе
        font_paths = [
            '/home/like/.fonts/Arial/Arial.ttf',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',  # Linux
            'C:/Windows/Fonts/arial.ttf',                       # Windows
            '/System/Library/Fonts/Arial.ttf',                  # macOS
            'DejaVuSans.ttf',                                   # Локальный
        ]

        font_registered = False
        for font_path in font_paths:
            if os.path.exists(font_path):
                try:
                    pdfmetrics.registerFont(TTFont('DejaVu', font_path))
                    font_registered = True
                    break
                except (OSError, ValueError):
                    continue

        # Если шрифт не найден, используем стандартный
        if not font_registered:
            print("Предупреждение: Шрифт для русского языка не найден. Текст может отображаться некорректно.")
            font_name = 'Helvetica'
        else:
            font_name = 'DejaVu'

        # Получаем стили
        styles = getSampleStyleSheet()
        title_style = styles['Heading1']
        title_style.fontName = font_name
        title_style.alignment = 1  # Центрирование

        normal_style = styles['Normal']
        normal_style.fontName = font_name
        normal_style.fontSize = 10

        # Создаем контент
        content = []

        # Заголовок
        title = Paragraph(f"Задачи на {date_label}", title_style)
        content.append(title)
        content.append(Spacer(1, 0.5*cm))

        # Подготавливаем данные для таблицы
        table_data = [['Время', 'Статус', 'Задача', 'Описание', 'Приоритет']]

        for idx, task in enumerate(tasks, 1):
            time_str = task['start_time'] if task['start_time'] else '--:--'

            # Статус
            status_map = {
                'NEEDS-ACTION': 'Ожидает',
                'IN-PROCESS': 'В работе',
                'COMPLETED': 'Выполнено',
                'CANCELLED': 'Отменено'
            }
            status = status_map.get(task['status'], task['status'])
            if task['completed']:
                status = '✓ Выполнено'

            # Название
            summary = task['summary'].replace('\n', ' ')

            # Описание (обрезаем если длинное)
            description = task['description'].replace('\n', ' ')
            if len(description) > 30:
                description = description[:27] + '...'
            if description == '' or description == 'None':
                description = '-'

            # Приоритет
            priority_map = {
                '1': 'Высокий',
                '2': 'Высокий',
                '3': 'Средний',
                '4': 'Средний',
                '5': 'Низкий',
                '6': 'Низкий',
                '7': 'Низкий',
                '8': 'Низкий',
                '9': 'Низкий'
            }
            priority = priority_map.get(str(task['priority']), '-')

            table_data.append([time_str, status, summary, description, priority])

        # Создаем таблицу
        table = Table(table_data, colWidths=[2*cm, 2*cm, 7*cm, 7*cm, 2*cm])

        # Стилизуем таблицу
        table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),  # Время по центру
            ('ALIGN', (4, 0), (4, -1), 'CENTER'),  # Приоритет по центру
            ('FONTNAME', (0, 0), (-1, -1), font_name),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('TOPPADDING', (0, 0), (-1, 0), 12),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BACKGROUND', (0, 0), (-1, 0), '#E0E0E0'),  # Заголовок серый
            ('GRID', (0, 0), (-1, -1), 0.5, '#CCCCCC'),  # Сетка
        ]))

        content.append(table)

        # Генерируем PDF
        doc.build(content)
        print(f"\n✓ PDF файл сохранен: {filename}")
        return filename

    except Exception as e:
        print(f"\n✗ Ошибка при генерации PDF: {e}")
        return None


def print_tasks(tasks, date_label):
    """Вывод списка задач в терминал."""
    if not tasks:
        print("\nНет задач на указанную дату.")
        return

    print(f"\n{'='*60}")
    print(f" Задачи на {date_label}")
    print(f"{'='*60}")

    # Статус и приоритет карты
    status_map = {
        'NEEDS-ACTION': 'Ожидает',
        'IN-PROCESS': 'В работе',
        'COMPLETED': '✓ Выполнено',
        'CANCELLED': 'Отменено'
    }
    priority_map = {
        '1': '🔴 Высокий',
        '2': '🔴 Высокий',
        '3': '🟡 Средний',
        '4': '🟡 Средний',
        '5': '🟢 Низкий',
        '6': '🟢 Низкий',
        '7': '🟢 Низкий',
        '8': '🟢 Низкий',
        '9': '🟢 Низкий'
    }

    for idx, task in enumerate(tasks, 1):
        time_str = task['start_time'] if task['start_time'] else '--:--'
        status = status_map.get(task['status'], task['status'])
        priority = priority_map.get(str(task['priority']), '')

        print(f"\n[{idx}] {time_str} | {status} {priority}")
        print(f"    Задача: {task['summary']}")

        if task['description'] and task['description'] != 'None':
            desc = task['description'].replace('\n', ' ')
            print(f"    Описание: {desc}")

    print(f"\n{'='*60}")
    print(f" Всего задач: {len(tasks)}")
    print(f"{'='*60}\n")


def main():
    """Главная функция."""
    # Проверка аргументов командной строки
    if len(sys.argv) < 2:
        print("Использование:")
        print("  python tasks.py today          - показать задачи на сегодня")
        print("  python tasks.py tomorrow       - показать задачи на завтра")
        print("  python tasks.py today --pdf    - экспорт задач на сегодня в PDF")
        print("  python tasks.py tomorrow --pdf - экспорт задач на завтра в PDF")
        sys.exit(1)

    # Определение режима (интерактивный или только просмотр)
    date_param = sys.argv[1].lower()
    interactive = '-i' in sys.argv or '--interactive' in sys.argv
    export_pdf = '-p' in sys.argv or '--pdf' in sys.argv

    # Определение даты
    today = datetime.now().date()

    if date_param == 'today':
        target_date = today
        date_label = today.strftime('%d.%m.%Y')
    elif date_param == 'tomorrow':
        target_date = today + timedelta(days=1)
        date_label = target_date.strftime('%d.%m.%Y')
    else:
        print(f"Неизвестный параметр: {date_param}")
        print("Используйте 'today' или 'tomorrow'")
        sys.exit(1)

    # Проверка учетных данных
    if not CALDAV_USERNAME or not CALDAV_PASSWORD:
        print("Ошибка: не заданы учетные данные!")
        print("Создайте файл .env на основе .env.example и укажите CALDAV_USERNAME и CALDAV_PASSWORD")
        sys.exit(1)

    # Подключение к CalDAV
    print("Подключение к CalDAV серверу...")
    client = get_caldav_client()

    # Получение списков задач
    print("Получение списков задач...")
    task_lists = get_task_lists(client)

    if not task_lists:
        print("Не найдено списков задач.")
        sys.exit(1)

    print(f"Найдено списков задач: {len(task_lists)}")

    # Получение задач
    print(f"Загрузка задач на {date_label}...")
    tasks = get_tasks_for_date(task_lists, target_date)

    # Экспорт в PDF или вывод в терминал
    if export_pdf:
        generate_pdf(tasks, date_label)
    else:
        print_tasks(tasks, date_label)


if __name__ == '__main__':
    main()
