"""Which everyday tools save something, which only answer, and which handle private information.

The agent treats these groups differently: a saving tool counts as the action a request asked for, is never repeated
by "do that again", cannot be undone by "undo that" (it says how to take the entry out instead), and asks first when
every action is set to ask. Tools that touch private information (notes, contacts, medication, a file's contents)
are kept out of the long-term memory and out of the prompts that recall it. Tests check every name against the
packs, so a tool added later cannot silently fall outside these groups.
"""
# The tracker tools that write to the person's lists.
SAVES = frozenset({
    "bill_add", "birthday_add", "bookmark_add", "calorie_log", "car_add", "checklist_check", "checklist_make",
    "contact_add", "exercise_log", "gratitude_add", "inventory_add", "lend_add", "lend_return", "medication_log",
    "mood_log", "note_add", "plant_water", "remove_entry", "sleep_log", "steps_log", "subscription_add",
    "warranty_add", "water_log", "weight_log",
})
# Tools whose answer is made up of what the person saved.
LOOKS_UP = frozenset({
    "bill_due", "bill_find", "birthday_find", "birthday_next", "bookmark_find", "calorie_today", "car_find",
    "checklist_next", "contact_find", "exercise_week", "gratitude_find", "inventory_find", "lend_find",
    "medication_today", "mood_summary", "note_find", "plant_status", "sleep_average", "steps_week",
    "subscription_find", "subscription_total", "warranty_expiring", "warranty_find", "water_today", "weight_trend",
})
# Tools that give an answer for a moment without saving anything.
ANSWERS = frozenset({
    "add_business_days", "add_percent", "add_time", "age_from_birthdate", "average_numbers", "base_convert", "bmi",
    "bmr", "business_days_between", "chinese_zodiac", "color_convert", "compound_interest", "cooking_convert",
    "discount_price", "easter_date", "factorial", "fuel_cost", "gcd_lcm", "grade_needed", "heart_rate_zones",
    "hourly_to_salary", "leap_year", "loan_payment", "median_numbers", "min_max_numbers", "moon_phase",
    "number_to_words", "pace_calculator", "paper_size", "percent_change", "percent_of", "prime_check", "recipe_scale",
    "roman_numeral", "salary_to_hourly", "savings_goal", "simple_interest", "sum_numbers", "time_difference",
    "tip_amount", "unix_timestamp", "week_number", "wind_chill", "zodiac_sign",
    "acronym_of", "anagram_check", "base64_text", "change_case", "dedupe_lines", "extract_emails", "extract_numbers",
    "extract_urls", "hash_text", "json_check", "lorem_ipsum", "morse_code", "nato_spell", "number_lines",
    "palindrome_check", "reading_time", "reverse_text", "slugify", "sort_lines", "text_diff", "url_encode_text",
    "word_frequency",
    "affirmation", "breathing_exercise", "magic_8_ball", "meal_idea", "proverb_of_day", "rock_paper_scissors",
    "stretch_break", "workout_idea",
    "count_by_type", "cpu_info", "folder_tree", "gpu_info", "list_printers", "memory_info", "scheduled_tasks",
    "usb_devices", "windows_updates",
    "find_tool", "tool_help",
})
# Choosing for the person is an action they asked for, even though nothing is saved.
CHOICES = frozenset({"decide_for_me", "pick_teams", "secret_santa", "shuffle_list"})
# A file's contents, a variable's value or a saved list: never kept in memory or recalled into a prompt.
PRIVATE = SAVES | LOOKS_UP | frozenset({"file_preview", "csv_summary", "env_variable"})
# What a spoken "do that again" must not repeat: another entry, another deletion, another draw of names.
NOT_REPEATED = (SAVES - {"water_log", "mood_log", "steps_log", "sleep_log", "weight_log", "calorie_log",
                         "exercise_log"}) | {"secret_santa"}
EVERYDAY_ACTIONS = SAVES | CHOICES
# Tools that only look or answer, so they never become "the last order" that "do that again" repeats.
LOOKING = LOOKS_UP | ANSWERS | {"file_preview", "csv_summary", "env_variable"}
