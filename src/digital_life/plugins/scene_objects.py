"""由识图与用户确认共同使用的场景物品词表。"""

OBJECTS = {
    "bed": "床",
    "coffee_machine": "咖啡机",
    "coffee_grinder": "磨豆机",
    "computer": "电脑或游戏主机",
    "books": "书籍或书架",
    "desk": "书桌或工作台",
    "chair": "椅子或沙发",
    "table": "餐桌或咖啡桌",
    "phone": "手机",
    "stove": "炉灶",
    "kettle": "烧水壶",
    "toilet": "坐便器",
    "sink": "盥洗台或水槽",
    "cat": "猫",
    "cat_bowl": "猫食碗",
}

BUILTIN_OBJECTS = {
    "room": [
        "bed",
        "computer",
        "books",
        "desk",
        "chair",
        "table",
        "phone",
        "stove",
        "kettle",
        "toilet",
        "sink",
        "cat",
        "cat_bowl",
    ],
    "corridor": [],
}
