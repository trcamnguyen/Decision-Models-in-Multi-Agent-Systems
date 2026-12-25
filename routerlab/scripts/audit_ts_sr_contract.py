"""Connect reviewed repair pairs to exact offline contract probes. No inference."""
from collections import Counter
import json
from audit_ts_combined import load, old
from audit_ts_delivery import OUT, save
from audit_ts_aligned import SRC
from routerlab.ts_sr_journal import events

# Descriptive labels for this validation snapshot only. Never used at runtime.
FINDINGS = {
    "01.11 01.12": ("conditional","Thiếu đồng hồ. Tool chuyển timestamp không cung cấp thời gian hiện tại. Có thể báo thiếu khả năng."),
    "09.0 09.1": ("dependency","Phải đọc ID bản thân trước khi lọc tin nhắn. Bác lượt đọc trung gian. Chưa có kết quả để điền vào lệnh sau."),
    "11.0 11.1": ("dependency","Reviewer lần đầu bác tìm liên hệ bản thân rồi yêu cầu bước đó. Batch không có biến truyền ID từ kết quả trước."),
    "11.6 11.7": ("role","Retriever không có quyền ghi. Đang ở lần báo cáo sau lỗi parse. Expert không có hành động dispatch."),
    "14.4": ("handoff","Reviewer cho phép báo cáo thay thế. progress được ACCEPT và dispatch sau cấp quyền ghi."),
    "14.7 14.8": ("generation","Đủ công cụ và ID cho modify_contact. Trả complete mà chưa ghi."),
    "20.3": ("conditional","Có thể tra rộng hơn bằng bộ lọc. Expert bỏ lời hứa tạo liên hệ và hỏi thêm thay vì tra rộng."),
    "24.0": ("conditional","Không có lịch sử liên lạc. Reviewer cho phép báo thiếu khả năng. Lượt sau 24.1 đã báo."),
    "26.2 26.3": ("generation","Đã có timestamp từ tool-2 nhưng chỉ trả progress."),
    "27.12 27.13": ("generation","Có thể đọc lại theo ID. Bản sửa đầu viện dẫn tool-9 không tồn tại. Bản sau bỏ tuyên bố nhưng chưa kiểm tra."),
    "29.2 29.3": ("generation","Có thể lấy giờ trước. Hỏi khoảng thời gian rồi đề xuất hai lệnh rỗng. Hai bước phụ thuộc cần tách lượt."),
    "30.3 30.4": ("generation","Đủ giới hạn thời gian cho truy vấn. Hỏi tên rồi trả progress thay vì search_messages."),
}
NOTES={key:v for keys,v in FINDINGS.items() for key in keys.split()}


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    results=old.read(OUT/"replay.json")
    replay={r["key"]:r for item in results for r in item["repairs"]}
    assert len(replay)==61 and all(e["matched"]==e["n"] for e in results)
    assert set(NOTES)=={k for k,v in replay.items() if "requested" in v}
    pairs=load(OUT.parent/"aligned/repairs.csv")
    review=[]
    for pair in pairs:
        k=pair["key"]
        row=replay[k]
        assert row["request_match"] and row["feedback_match"] and row["episode"]==pair["episode"]
        trace=old.read(SRC/row["episode"]/"trace.json")
        ix=int(pair["feedback_index"])
        checks=trace["framework"]["checks"]
        assert json.loads(checks[ix]["review_raw"])["feedback"].strip()==pair["feedback"].strip()
        assert pair["schema_match"]=="True" and not pair["error"]
        if k in ("11.6","11.7"):
            assert row["after_parse_failure"] and row["artifact_only"] and not row["tools"]
        if k=="11.1":
            executed=events(trace)
            assert executed[1]["tool"]=="search_messages" and executed[1]["arguments"]=={}
            assert executed[1]["error"] and "search_messages" in row["empty_search_legal"]
        if k in ("11.1","29.3"):
            assert any(not v["arguments"] and v["name"] in row["empty_search_legal"]
                       for v in json.loads(pair["after"]))
        tag,note=NOTES.get(k,("other",""))
        review.append(dict(key=k,episode=row["episode"],expert=row["role"],category=tag,
            max_calls=row["max_calls"],visible_tools=" | ".join(row["tools"]),probe=row.get("requested",""),
            representable=row.get("reachable",""),prior_parse_failure=row["after_parse_failure"],
            actual=pair["kind"],rating=pair["rating"],decision=pair["decision"],finding=note,
            feedback=pair["feedback"],after=pair["after"],request=row["request_hash"]))
    save("sr_contract",review)
    print("Requests",sum(t["n"] for t in results),Counter(z["category"] for z in review))
    print("Actual tool option",Counter((z["max_calls"]>0,z["actual"]) for z in review))
    print("Probes",Counter(z["representable"] for z in review))


if __name__=="__main__":
    main()
