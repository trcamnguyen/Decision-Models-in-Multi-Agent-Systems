# Drex Max v2 trên 129 mẫu ToolSandbox

Lượt chạy Drex Max v2 dùng bản sao đã đóng băng của pilot 24 mẫu. Cấu hình chỉ đổi tên lượt chạy và manifest 129 mẫu. Router vẫn dùng state v3, bàn giao bằng chứng, danh sách tool theo role và tập lựa chọn gồm các role hoặc `STOP`. Executor và user simulator dùng Qwen3.5-9B. Giới hạn là 12 dispatch, 16 tool call mỗi task và 7 tool call mỗi dispatch. Toàn bộ 129 task của Drex được chạy mới. [Cấu hình Drex](../runs/freeze-ts-drex-max-v2-20261215/configs/full_drex.yaml)

Hai đối chứng là các run 129 mẫu đã lưu của PPLX + bàn giao và single agent trên cùng manifest, seed 42. PPLX dùng cùng giao thức bàn giao với Drex. Single agent dùng toàn bộ tool được scenario cấp và workflow tự quyết định thời điểm kết thúc. Các run diễn ra ở các thời điểm khác nhau, nên dữ liệu tool trực tiếp và hội thoại mô phỏng có thể thay đổi. Các so sánh dùng cùng `task_id` và có tính mô tả.

- **End-task pass (ETP)** chấm theo hậu điều kiện, câu trả lời đã gửi hoặc giải thích blocker, tùy nhóm task. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)
- **Dừng thiếu phản hồi cuối** đếm các episode kết thúc bằng `STOP` hợp lệ mà finalization không phát phản hồi cuối. Lượt `STOP` phát được phản hồi đang chờ được tính là có phản hồi. Chạm budget được ghi riêng. Với single agent, số này mô tả thao tác dừng tự động của workflow. Một thao tác đã đạt đúng hậu điều kiện có thể pass dù không có lời xác nhận.
- **Chi phí** cộng chi phí router, executor và user simulator được ghi trong trace của các episode hoàn tất. PPLX dùng endpoint miễn phí. Các lượt gọi tool bên ngoài và chi phí có thể phát sinh trước khi một episode bị gián đoạn bởi nhà cung cấp nằm ngoài số này.

Nhà cung cấp trả `429 Model busy` trong giai đoạn đầu. Lượt chạy giữ lại các cặp trace và kết quả chấm đã lưu, rồi tiếp tục tuần tự với cùng model, payload và ngân sách. Triển khai duy trì thứ tự của từng shard, với cơ chế đưa task gặp lỗi tạm thời về cuối hàng chờ để thử lại.

Trace xác nhận Drex chạy và được chấm đủ **129/129 task**. Cả 129 payload ban đầu của Drex và PPLX trùng nhau, gồm state, danh sách tool theo role và ngân sách. OpenRouter trả về checkpoint `nace-ai/drex-max-v2-20261214` trong toàn bộ lượt Drex.

## End-task pass theo nhóm

| Nhóm | Single agent | PPLX + bàn giao | Drex Max v2 + bàn giao |
|---|---:|---:|---:|
| Thay đổi trạng thái | 27/51 | **29/51** | 26/51 |
| Tra cứu | **34/50** | 26/50 | 25/50 |
| Thiếu thông tin | **4/28** | 2/28 | 1/28 |
| **Tổng** | **65/129 (50,4%)** | 57/129 (44,2%) | 52/129 (40,3%) |

So với PPLX trên các cặp cùng task ID, Drex đạt thêm 4 task và mất 9 task. Chênh lệch ròng theo nhóm lần lượt là −3, −1 và −1. So với single agent, Drex đạt thêm 8 task và mất 21 task. Lợi thế tra cứu ở pilot 24 mẫu không lặp lại trên bộ 129 mẫu. Drex đạt 25/50 so với 26/50 của PPLX.

## Dừng thiếu phản hồi cuối

| Nhóm | Single agent, dừng tự động | PPLX + bàn giao | Drex Max v2 + bàn giao |
|---|---:|---:|---:|
| Thay đổi trạng thái | 21 | 1 | 1 |
| Tra cứu | 2 | 8 | 10 |
| Thiếu thông tin | 3 | 13 | 12 |
| **Tổng dừng thiếu phản hồi** | **26** | **22** | **23** |
| Trong đó fail ETP | 11 | 21 | 22 |
| Chạm giới hạn dispatch, tính riêng | 10 | 9 | 6 |

Drex ít chạm giới hạn dispatch hơn PPLX, nhưng có nhiều hơn 2 lượt `STOP` thiếu phản hồi cuối ở nhóm tra cứu. Nếu tính cả các task chạm giới hạn, nhóm tra cứu có 13/50 lượt thiếu phản hồi cuối ở Drex và 14/50 ở PPLX. Trong 10 lượt `STOP` thiếu phản hồi tra cứu của Drex, 6 lượt vẫn còn cả ngân sách tool và dispatch. 15 trong 26 lượt single agent tự dừng thiếu phản hồi vẫn đạt ETP vì tác vụ thay đổi trạng thái đã hoàn tất.

Một ca tra thời tiết Drex gặp timeout geocoder. Quỹ đạo đã thử lại cùng truy vấn và nhận được kết quả rỗng hợp lệ trước khi router dừng với 9 tool call và 8 dispatch còn lại. Audit giữ kết quả quan sát được là fail do không gửi phản hồi cuối. Không có episode Drex nào kết thúc bằng lỗi executor, lỗi quyết định hoặc hết thời gian.

## Chi phí mô hình cho 129 task

| Thành phần, USD | Single agent | PPLX + bàn giao | Drex Max v2 + bàn giao |
|---|---:|---:|---:|
| Router | 0 | 0 | 0,06212 |
| Executor và user simulator | 0,41421 | 0,16852 | 0,15663 |
| **Tổng** | **0,41421** | **0,16852** | **0,21876** |

Drex tốn hơn PPLX **29,8%** theo chi phí quan sát, dù phần executor và user simulator thấp hơn khoảng **7,1%**. Phí router của Drex lớn hơn phần tiết kiệm đó. So với single agent, Drex giảm **47,2%** chi phí mô hình và hoàn thành ít hơn **13 task**. Trên bộ này, PPLX có cả ETP cao hơn lẫn chi phí thấp hơn Drex.

[Kết quả tổng hợp](../runs/freeze-ts-drex-max-v2-20261215/analysis/full129_results.json) · [Audit từng task](../runs/freeze-ts-drex-max-v2-20261215/analysis/full129_audit.csv) · [Summary của lượt Drex](../runs/freeze-ts-drex-max-v2-20261215/runs/full_drex/full129-s42/summary.json)
