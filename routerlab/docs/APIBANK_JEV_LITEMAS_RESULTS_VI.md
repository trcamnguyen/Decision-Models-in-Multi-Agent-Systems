# API-Bank · kiểm chứng Jev-LiteMAS với expert Qwen3.5-9B

> Tài liệu giai đoạn trước. Xem [báo cáo ETP trên 242 nhiệm vụ](../reports/apibank/README.md) và [hướng dẫn hiện tại](../APIBANK_VI.md). Một số tệp kết quả trung gian chỉ lưu trong kho nội bộ.

> **Dữ liệu lịch sử.** Scorer này có cả lỗi cho qua và lỗi bác nhầm. Không dùng 4/8 bên dưới để xếp hạng. Xem [kiểm định và chấm lại từ trace](APIBANK_SCORER_AUDIT_VI.md).

[Thiết kế](APIBANK_JEV_LITEMAS_DESIGN_VI.md) · [Kế hoạch và cách chạy](APIBANK_JEV_LITEMAS_PLAN_VI.md) · [Manifest](../manifests/apibank_jev_s42.json)

**Kết quả kiểm tra luồng.** Cả bốn phương pháp đạt 4/8 trên cùng ba episode. Jev sửa đúng một điểm và làm hỏng một điểm trong cùng hội thoại. Cả chín quyết định tiếp tục của Jev-LiteMAS đều gọi lại proposer. Chưa quan sát được lợi ích từ chuyển vai trên dữ liệu này. Chỉ chạy inference với model thật trên tám điểm lấy từ mẫu phát triển. Không so 50% với điểm của paper.

## Model thật, 32/32 dự đoán có điểm, không có lỗi hạ tầng

| Phương pháp | Đúng | Lần sinh / episode | Token sinh¹ / episode | Jev call / episode | Giây / episode | USD / episode |
|---|---:|---:|---:|---:|---:|---:|
| Single | 4/8 | 2,67 | 1.329 | 0 | 3,97 | 0,000103 |
| Proposer → verifier → STOP | 4/8 | 5,33 | 2.794 | 0 | 8,27 | 0,000216 |
| Jev chỉ định tuyến | 4/8 | 8,67 | 4.976 | 7,67 | 21,50 | 0,000762 |
| Jev-LiteMAS | 4/8 | 7,33 | 4.070 | 11,33 | 20,49 | 0,000867 |

¹ Tổng input và output của expert và reviewer. Tách token quyết định theo paper. Jev-LiteMAS dùng thêm 12.067 token quyết định mỗi episode. Chi phí gồm mọi thành phần theo usage provider. Tổng bốn nhánh 0,005843 USD. Giây tính từ khi bắt đầu dự đoán đến khi chốt call, gồm thời gian kiểm tra số dư trước mỗi request, loại trừ tải model checker và chấm. Không dùng số này để suy ra tốc độ riêng của model.

Đối chiếu ID (lưu riêng) · Thống kê (lưu riêng) · Protocol (lưu riêng). Các artifact trong runs chỉ có ở workspace chạy thử.

- Cùng kết quả phân tầng 0/1 ở L1, 1/2 ở L2 và 3/5 ở L3. Nhánh đầy đủ gọi 19 lượt proposer, 0 binder, 0 verifier và 3 reviewer. Jev trả 16 PASS, 3 ESCALATE. Reviewer trả 1 ACCEPT, 2 REVISE. Sáu điểm kết thúc bằng STOP, hai điểm hết ngân sách. Nhánh chỉ định tuyến gọi lại proposer 18 lần. Test giả lập bao phủ chuyển vai. Trong chạy thật chỉ chuỗi cố định đã dùng verifier.
- L3-100-001 (lưu riêng) có ba bản nháp tìm meeting. Reviewer nhầm hai bản trước là hành động đã thực hiện. Feedback yêu cầu tìm email khiến expert thay đổi đáp án. Cả ba đối chứng giữ meeting và đúng. L3-100-003 (lưu riêng) cho thấy tác dụng ngược lại. Reviewer phát hiện chưa có schema gửi email. Proposer đổi từ gọi EmailReminder quá sớm sang tìm công cụ đó, lần sửa được PASS. Ba đối chứng đều sai.
- L3-100-005 (lưu riêng) cho thấy cả bốn nhánh sao chép mẫu ApiName(key='value'). Jev cho PASS và STOP. L2-011-005 (lưu riêng) dùng cụm mô tả triệu chứng dài hơn từ khóa tham chiếu và bị bác. Không nên quy toàn bộ sai khác cho router.
- Phiên bản thử tiếp theo nên ghi rõ từng bản nháp chưa thực thi và yêu cầu router chỉ xét một lần gọi kế tiếp. Kiểm thử riêng việc cho phép chọn lại chính mình. Không thay đổi protocol đã chạy hoặc loại điểm sau khi thấy kết quả.

## Replay toàn mẫu, không gọi expert hoặc Jev

Replay (lưu riêng) dùng tham số tham chiếu tuần tự hóa lại rồi qua parser, ToolManager và checker upstream. Có **388/447** lần được chấp nhận. L1 đạt 131/158, L2 đạt 27/44, L3 đạt 230/245. Cả 447 vị trí đều có kết quả. Đây là phép kiểm tra tương thích của bộ chấm. Con số này không phải accuracy của model hay giới hạn trên lý thuyết.

| Nhóm bị bác | Số điểm | Bằng chứng |
|---|---:|---|
| ToolSearcher | 18 | 11 L2 khớp tên công cụ nhưng khác nội dung schema, ví dụ mô tả GetUserToken (lưu riêng). 2 L2 khác tên. 5 L3 tìm AddMeeting lại trả QueryMeeting. |
| RecordHealthData | 12 | Ví dụ (lưu riêng) parser giữ chuỗi biểu diễn danh sách và tool báo sai định dạng. |
| AddMeeting, MovieRecommendations ở L3 | 10 | Tham số attendees hoặc preferences dạng danh sách đi qua parser thành chuỗi. |
| TimedSwitch, CancelTimedSwitch | 3 | ToolManager bác khóa device_id của dữ liệu gốc. |
| Các API khác ở L1–2 | 16 | Gồm ba QueryScene. Điểm L1 trong smoke (lưu riêng) đúng tên và tham số nhưng kết quả chứa tên thiết bị viết thường, khác nhãn. |

Giữ cả 59 điểm trong mẫu. Cần tách riêng một thí nghiệm về độ tương thích giữa phiên bản dữ liệu, parser và checker nếu muốn sửa các sai khác này. Không sửa scorer để nâng điểm. Các nhánh trong smoke dùng cùng manifest, code hash, input ban đầu và evaluator. Chưa có đủ episode độc lập để suy luận thống kê.
