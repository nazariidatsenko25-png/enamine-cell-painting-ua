# Вихідні матеріали

[Офіційне завдання](https://drive.google.com/file/d/135iE43fodpS--FToDE2UzWD1IN-7AOgO/view?usp=drive_link) · [Тека організаторів](https://drive.google.com/drive/folders/1MkE0jpASuoCsN_VYCDb9Z49ZVUOn98Vc?usp=drive_link)

Збережіть структуру тек із Google Drive. Перевірка --raw використовує лише два CSV. XLSX стануть у пригоді для візуального звіряння.

```text
data/raw/
├── main-task/
│   ├── CP_4T1summary_by_well_raw_data_main_task.csv
│   └── CP_4T1_main_task_plate_map.xlsx
└── bonus-task/
    ├── CP_MDA_MB_231_summary_by_well_bonus_task.csv
    └── CP-MDA-MB_231_plate_map.xlsx
```

Карти в машиночитаному форматі лежать у contracts/main_map.csv і contracts/bonus_map.csv. Для X у межах H14–L17 використовуються 20 із 85 рядків. Вихідні файли, кеш референсів і результати виключені з Git.
