"""单房间中可执行、可重复回放的本地物件操作。"""

from digital_life.world.policy import MODEL_KIT_STEPS, NOODLE_PRODUCTS, NOODLE_STOCK

PHONE_APPS = (
    ("notebook", "查看本地便签", "便签"),
    ("reading_list", "查看虚拟阅读清单", "阅读清单"),
    ("calendar", "查看本地作息日历", "作息日历"),
)


def noodle_product(product_id: str | None) -> dict:
    return NOODLE_PRODUCTS.get(product_id) or NOODLE_PRODUCTS[NOODLE_STOCK[0]]


def expand_noodle_stock(inventory: dict, objects: dict) -> None:
    # 存档没有逐款库存时，保留已有数量，再把新增口味和相应水量补入一次。
    stock = objects.get("noodles") or {"prepared": [], "activities": {}}
    legacy = NOODLE_STOCK[:2]
    remaining = min(inventory["instant_noodles"], len(legacy))
    first = stock.pop("opened", 0) % len(legacy)
    unopened = [legacy[(first + index) % len(legacy)] for index in range(remaining)]
    new_products = NOODLE_STOCK[len(legacy) :]
    stock["unopened"] = [*unopened, *new_products]
    objects["noodles"] = stock
    inventory["instant_noodles"] += len(new_products)
    inventory["water_units"] += len(new_products)


def start_noodles(objects: dict, activity: dict) -> None:
    stock = objects["noodles"]
    shelf = stock["unopened"] if activity["kind"] == "prepare_noodles" else stock["prepared"]
    product_id = shelf.pop(0) if shelf else NOODLE_STOCK[0]
    stock["activities"][activity["activity_id"]] = product_id


def finish_noodles(objects: dict, activity: dict) -> dict:
    stock = objects["noodles"]
    product = noodle_product(stock["activities"].pop(activity["activity_id"], None))
    if activity["kind"] == "prepare_noodles":
        stock["prepared"].append(product["id"])
    return product


def start_device(objects: dict, activity: dict) -> dict:
    device = "phone" if activity["kind"] == "use_phone" else "computer"
    state = objects[device] or {"sessions": 0}
    app, action, title = (
        PHONE_APPS[state["sessions"] % len(PHONE_APPS)]
        if device == "phone"
        else ("project_notebook", "打开项目进度", "项目笔记")
    )
    state.update(activity_id=activity["activity_id"], application=app, action=action, title=title)
    objects[device] = state
    return {"device": device, "application": app, "action": "open"}


def finish_device(objects: dict, project: dict, activity: dict) -> tuple[str, dict]:
    device = "phone" if activity["kind"] == "use_phone" else "computer"
    if not objects[device] or objects[device].get("activity_id") != activity["activity_id"]:
        start_device(objects, activity)
    state = objects[device]
    state["sessions"] += 1
    result = {"device": device, "application": state["application"], "sessions": state["sessions"]}
    if device == "computer":
        # 只同步检查点标识与计数。公开操作回执不复制稿件正文。
        revision = len(project["checkpoints"])
        state["read_revision"] = revision
        result["checkpoint_count"] = revision
    return f"{state['action']} · 本次浏览记录已保存", result


def assemble(objects: dict) -> tuple[str, dict]:
    steps = objects["model_kit"] or []
    if len(steps) < len(MODEL_KIT_STEPS):
        steps.append(MODEL_KIT_STEPS[len(steps)])
    objects["model_kit"] = steps
    return f"拼胶工序已保存 · {steps[-1]}", {"phase": steps[-1], "completed": len(steps)}


def maintain_server(objects: dict) -> tuple[str, dict]:
    server = objects["virtual_server"] or {"health": "degraded", "checks": 0, "repairs": 0}
    before = server["health"]
    server["checks"] += 1
    if before == "degraded":
        server["repairs"] += 1
        server["health"] = "healthy"
    objects["virtual_server"] = server
    result = {"before": before, "after": server["health"], "repair_attempted": before == "degraded"}
    if result["repair_attempted"]:
        return "虚拟服务器已修复并通过复查", result
    return ("虚拟服务器例行复查正常" if before == "healthy" else "虚拟服务器复查仍异常"), result


def care_for_cat(cat: dict, activity_kind: str) -> tuple[str, dict]:
    if activity_kind == "clean_litter":
        cat["litter_need"] = 0
        return "已为虚拟猫清理猫砂盆", dict(cat)
    feeding = activity_kind == "feed_cat"
    need = "hunger" if feeding else "play_need"
    cat[need] = max(0, cat[need] - (55 if feeding else 60))
    return ("已为虚拟猫补充一份猫粮" if feeding else "已和虚拟猫玩一会儿"), dict(cat)
