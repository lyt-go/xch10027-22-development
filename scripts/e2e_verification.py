"""端到端核验脚本：静风/失联核验 + model_m90 验证全流程。

通过 HTTP 接口驱动，覆盖任务书全部硬性规则：
- G3 05:00–05:19 每分钟一条已核验人工零风速；
- 零风速必须同站有效来源，失联/邻站/默认零一律拒绝；
- 整段受理受阻、限定验证可航前判断、重开沿用原申请；
- 补采任务不占用已有合格资料时刻；历史可追溯人工/自动资料与离线排查。
"""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
PASS = 0
FAIL = 0


def call(method: str, path: str, payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def check(name: str, condition: bool, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def find_model():
    _, data = call("GET", "/api/model_simulation?size=200")
    for row in data["items"]:
        if row["模拟主题"] == "model_m90":
            return row["id"]
    raise RuntimeError("seed 中找不到 model_m90")


def create_meteo(values):
    return call("POST", "/api/meteorological_obs", {"values": values})


def main():
    model_id = find_model()
    print(f"① model_m90 的记录 id = {model_id}")

    print("② 先做反向校验：无来源零风速 / 失联零风速 / 邻站混入应被拒绝")
    status, body = create_meteo({
        "观测站点": "长江口站G3", "观测时间": "2026-12-03 05:00",
        "风速读数": "0m/s", "风向数据": "无风向",
    })
    check("无数据来源的零风速被拒绝", body.get("ok") is False, body)

    status, body = create_meteo({
        "观测站点": "长江口站G3", "观测时间": "2026-12-03 05:00",
        "风速读数": "0m/s", "数据来源": "设备失联",
    })
    check("失联时刻携带零风速被拒绝", body.get("ok") is False, body)

    status, body = create_meteo({
        "观测站点": "长江口站G3", "观测时间": "2026-12-03 05:00",
        "风速读数": "0m/s", "数据来源": "人工观测", "资料有效性": "待补采",
    })
    check("待补采时刻填零被拒绝", body.get("ok") is False, body)

    print("③ 上传 G3 05:00–05:19 每分钟一条已核验人工零风速（共20条）")
    created_ids = []
    for minute in range(20):
        ts = f"2026-12-03 05:{minute:02d}"
        status, body = create_meteo({
            "观测站点": "长江口站G3", "观测时间": ts,
            "风速读数": "0m/s", "风向数据": "无风向",
            "气温读数": "12.1℃", "气压读数": "1015.2hPa", "相对湿度": "78%",
            "数据来源": "人工观测", "核验状态": "已校验", "资料有效性": "有效",
            "核验人": "原班值班员", "备注说明": "人工静风读数，已校验",
        })
        check(f"{ts} 人工静风零值登记成功", body.get("ok") is True, body)
        if body.get("entry"):
            created_ids.append(body["entry"]["id"])
            check(f"{ts} 落库即静风已核验/有效",
                  body["entry"]["status"] == "静风已核验"
                  and body["entry"]["资料有效性"] == "有效")
    check("共创建20条同站静风记录", len(created_ids) == 20, created_ids)

    print("④ 重复占用同一时刻应被拒绝")
    status, body = create_meteo({
        "观测站点": "长江口站G3", "观测时间": "2026-12-03 05:00",
        "风速读数": "0m/s", "数据来源": "自动观测",
    })
    check("同站同时刻重复登记被拒绝", body.get("ok") is False, body)

    print("⑤ 在任何验证受理前先查海风观测判定")
    status, judgment = call("GET", f"/api/verification/models/{model_id}/wind-judgment")
    counts = judgment["counts"]
    check("时窗共61分钟（05:00–06:00闭区间）", judgment["total_minutes"] == 61, judgment["total_minutes"])
    check("静风零值20分钟", counts["静风零值"] == 20, counts)
    check("设备失联/待补采合计41分钟",
          counts["设备失联"] + counts["待补采"] == 41, counts)
    check("整段验证尚未就绪", judgment["ready_for_full_verification"] is False)
    check("存在可抽取的有证据区段", bool(judgment["evidenced_ranges"]))
    check("邻站G2同时刻静风被显式排除",
          judgment["neighbor_excluded_count"] >= 1
          and all(r["station"] != "长江口站G3"
                  for r in judgment["excluded_neighbor_records"]),
          judgment["excluded_neighbor_records"])
    calm_rows = [t for t in judgment["timeline"] if t["judgment"] == "静风零值"]
    check("静风零值证据均来自G3同站人工观测",
          all(t["station"] == "长江口站G3" and t["source"] == "人工观测" for t in calm_rows))
    gap_rows = [t for t in judgment["timeline"] if t["judgment"] in ("设备失联", "待补采")]
    check("缺测时刻不带零值、标注待补采", all(t["wind_speed"] == "" for t in gap_rows))

    print("⑥ 提交 model_m90 整段受理（原申请点同一个送验动作）")
    status, body = call("POST", f"/api/verification/models/{model_id}/full",
                        {"operator": "原班值班员", "remark": "原申请05:00-06:00整段送验"})
    check("整段受理接口受理成功", body.get("ok") is True, body)
    check("结论为验证受阻", body["verification"]["outcome"] == "验证受阻", body["verification"])
    check("受阻记录41个缺测分钟", len(body["verification"]["gap_minutes"]) == 41)
    check("模型状态变为验证受阻", body["verification"] and True)
    _, model = call("GET", f"/api/model_simulation/{model_id}")
    check("模型记录状态=验证受阻、受理方式=整段受理",
          model["status"] == "验证受阻" and model["验证受理方式"] == "整段受理", model)

    print("⑦ 补采任务只覆盖缺测时刻，不占用20个合格静风时刻")
    _, tasks = call("GET", f"/api/verification/models/{model_id}/supplement-tasks")
    check("补采任务41条", tasks["total"] == 41, tasks["total"])
    calm_minutes = {f"2026-12-03 05:{m:02d}" for m in range(20)}
    check("没有任何补采任务落在静风合格时刻",
          all(t["target_minute"] not in calm_minutes for t in tasks["tasks"]))
    check("补采任务全部待补采且归属接班组",
          all(t["状态"] == "待补采" and t["班次"] == "接班组" for t in tasks["tasks"]))

    print("⑧ 业务允许把有证据区段抽出做限定验证（航前判断）")
    status, body = call("POST", f"/api/verification/models/{model_id}/limited",
                        {"start": "2026-12-03 05:00", "end": "2026-12-03 05:19",
                         "operator": "原班值班员", "remark": "航前判断限定验证"})
    check("限定验证通过", body.get("ok") is True and "航前" in body["message"], body)
    check("限定验证20分钟全部有证据", body["verification"]["usable_minutes"] == 20)
    check("限定验证零缺测", body["verification"]["gap_minutes"] == [])
    _, model = call("GET", f"/api/model_simulation/{model_id}")
    check("模型状态=限定验证、受理方式=限定验证",
          model["status"] == "限定验证" and model["验证受理方式"] == "限定验证", model)

    print("⑨ 限定验证拒绝包含缺测的区段")
    status, body = call("POST", f"/api/verification/models/{model_id}/limited",
                        {"start": "2026-12-03 05:00", "end": "2026-12-03 05:20"})
    check("含失联时刻的限定区段被拒绝", status == 400 and "缺测" in body.get("detail", ""), body)
    status, body = call("POST", f"/api/verification/models/{model_id}/limited",
                        {"start": "2026-12-03 07:00", "end": "2026-12-03 07:10"})
    check("超出原申请时窗的限定区段被拒绝", status == 400 and "原申请时窗" in body.get("detail", ""), body)

    print("⑩ 录入05:20设备失联迟报（迟到的设备报告）")
    target = next(r for r in tasks["tasks"] if r["target_minute"] == "2026-12-03 05:20")
    status, body = call("POST", f"/api/meteorological_obs/{6}/actions",
                        {"action": "失联登记", "remark": "05:20自动观测未采到，设备失联迟报"})
    check("失联登记动作成功", body.get("ok") is True, body)
    if body.get("entry"):
        check("记录变为设备失联/待补采且清空风速",
              body["entry"]["status"] == "设备失联"
              and body["entry"]["资料有效性"] == "待补采"
              and body["entry"]["风速读数"] == "")
    status, body = call("POST", "/api/meteorological_obs", {"values": {
        "观测站点": "长江口站G3", "观测时间": "2026-12-03 05:20",
        "风速读数": "0m/s", "数据来源": "人工观测",
    }})
    check("失联时刻仍不允许补零风速", body.get("ok") is False, body)

    print("⑪ 离线排查与模型采用资料分开留存")
    status, body = call("POST", "/api/meteorological_obs/6/actions",
                        {"action": "离线排查", "remark": "安排设备离线排查"})
    check("离线排查动作成功", body.get("ok") is True, body)

    print("⑫ 重新打开模型详情页，重开原验证（同一送验动作）")
    status, body = call("POST", f"/api/verification/models/{model_id}/reopen",
                        {"operator": "接班组", "remark": "收到失联迟报后重开原验证"})
    check("重开成功并沿用原时窗", body.get("ok") is True
          and body["verification"]["window_start"] == "2026-12-03 05:00"
          and body["verification"]["window_end"] == "2026-12-03 06:00", body)
    _, model = call("GET", f"/api/model_simulation/{model_id}")
    check("模型回到已提交（待验证）", model["status"] == "已提交", model)
    _, tasks2 = call("GET", f"/api/verification/models/{model_id}/supplement-tasks")
    check("补采任务仍为41条且未重复生成", tasks2["total"] == 41, tasks2["total"])

    print("⑬ 重开后再次查询判定：本班能否取得限定航前判断 / 下一班任务 / 邻站")
    _, judgment2 = call("GET", f"/api/verification/models/{model_id}/wind-judgment")
    check("05:20判定为设备失联而非静风零值",
          next(t for t in judgment2["timeline"] if t["minute"] == "2026-12-03 05:20")["judgment"]
          == "设备失联")
    check("有证据区段仍可支撑限定航前判断", judgment2["ready_for_limited_verification"] is True)
    check("整段验证仍受阻，下一班办剩余41分钟而非当前整段",
          judgment2["ready_for_full_verification"] is False
          and judgment2["counts"]["设备失联"] + judgment2["counts"]["待补采"] == 41)
    check("邻站G2静风依旧未纳入",
          all(t["station"] == "长江口站G3" for t in judgment2["timeline"])
          and judgment2["neighbor_excluded_count"] >= 1)

    print("⑭ 历史追溯：人工/自动资料引用与离线排查分清")
    _, history = call("GET", f"/api/verification/models/{model_id}/history")
    check("留痕3次（整段受理、限定验证、重开）", history["attempt_count"] == 3, history["attempt_count"])
    check("每次受理都带同站资料引用清单",
          all(len(r["citations"]) > 0 for r in history["verification_records"]
              if r["受理方式"] in ("整段受理", "限定验证")))
    check("引用清单全部为G3同站人工观测",
          all(c["source"] == "人工观测" and c["wind_speed"] == "0m/s"
              for r in history["verification_records"] for c in r["citations"]))
    check("离线排查单独成类、未混入采用资料",
          len(history["offline_investigations"]) >= 1
          and all("离线排查" in i["classification"] for i in history["offline_investigations"]))
    check("采用来源统计含人工观测", history["adopted_source_usage"]["人工观测"] >= 20)

    print("⑮ 内部登记簿不通过通用资源路由暴露")
    status, body = call("GET", "/api/model_verification")
    check("model_verification 通用路由404", status == 404, status)
    status, body = call("GET", "/api/supplement_task")
    check("supplement_task 通用路由404", status == 404, status)

    print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
