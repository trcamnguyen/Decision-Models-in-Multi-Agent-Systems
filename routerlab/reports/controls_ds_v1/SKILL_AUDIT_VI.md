# Kiểm định SkillOrchestra trên ToolSandbox

**Kết luận.** Bản DeepSeek đã học được handbook 29 kỹ năng. Phép chọn trên validation đã bỏ qua những hành động đúng và chọn bản 12 kỹ năng có mức phân biệt worker rất thấp. Khi thực thi, adapter bắt buộc có trọng số kỹ năng hợp lệ mới cho đi tiếp và có thể chọn worker thiếu đúng tool cần dùng. Không đủ căn cứ quy mức giảm cho bản thân DeepSeek, Qwen hay thuật toán SkillOrchestra.

[Kiểm đếm từ mã và trace](skill_audit.json) · [39 lượt validation](skill_validation.csv) · [73 cặp test](skill_transfer.csv) · [Mã kiểm định offline](../../scripts/audit_skill_handbook_transfer.py)

## 1. Bản cũ đã làm tốt điều gì?

Đã xác minh cùng 43 ID train, 13 validation và 73 test. Mã băm cấu hình cùng handbook khớp với bản cũ. Bản cũ điều phối bằng Gemini 3.8 Flash, bản mới bằng DeepSeek V4.1 Flash 1214. Cùng tên checkpoint worker Qwen3.5-9B, nhưng bản mới cố định nhà cung cấp Flex, thay giao diện điều phối, một số vai trò, giới hạn sinh, tương tác simulator và quy tắc dừng. Điểm cũ lấy từ `paired-s42/official-baseline-metrics-audit.json`, điểm mới là ETP 1.1 sơ bộ. Năm task cũ từng vượt 7 tool trong một lượt giao việc. Không dùng hai điểm để ước lượng tác động riêng của model hay handbook.

| Quan sát | Cũ | Mới |
|---|---:|---:|
| Kỹ năng sau tinh chỉnh → khi test | 24 → 24 | 29 → 12 |
| Số handbook thực sự so sánh trên validation | 1 | 3 |
| Số task validation đạt similarity bằng 1 của bản chọn | 4/13 | 4/13 |
| Test kết thúc bằng policy_stop | 73/73 | 23/73 |
| Test dừng do đầu ra router sai | 0 | 27 |
| Test dừng vì lặp | 0 | 19 |
| ETP theo từng đợt | 48/73 | 15/73 |

[Bản cũ](../../src/routerlab/toolsandbox/native_skills.py#L64) đưa handbook dạng văn bản cho Gemini và cho chọn trực tiếp mode, worker, instruction bằng function calling với enum. Có một lần yêu cầu sửa nếu gọi sai. Chỉ ghi nhận một đầu ra sai và không có task kết thúc vì sai format. Worker trả lời cuối luôn là outcome_verifier. Gemini có thể chọn worker từ mô tả và ngữ cảnh. Điểm 48/73 vì thế chưa chứng minh năng lực phân biệt worker của riêng handbook cũ. Bản cũ có 6 hồ sơ dùng tên vai trò làm khóa, không tách riêng từng mode như 8 hồ sơ mới.

Trong 27 ID dừng do router sai ở bản mới, bản cũ đạt 19 và bản mới đạt 1. Trong 19 ID dừng do lặp, bản cũ đạt 13 và bản mới đạt 0. Hai nhóm cộng lại chênh 31 trong tổng chênh 33 task. Đó là phân nhóm theo kết cục quan sát được. Không suy ra sửa hai lỗi sẽ lấy lại 31 task.

## 2. Đối chiếu mã gốc

Đọc checkout sạch [jiayuww/SkillOrchestra tại be0603b](https://github.com/jiayuww/SkillOrchestra/tree/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4) đã ghim trong cấu hình dự án. Mốc đối chiếu là chương trình agent orchestration FRAMES với chiến lược mặc định weighted_avg. Đây là mã thực thi cho FRAMES, không có adapter chính thức của tác giả cho ToolSandbox trong đường chạy này.

| Khâu | Mã tác giả | Thực tế trên ToolSandbox mới |
|---|---|---|
| Exploration | [pipeline.py, 371–442](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/scripts/pipeline.py#L371) chạy từng tổ hợp stage và model, các stage khác dùng model mặc định | [Adapter](../../scripts/control_ts_learning.py#L81) đổi worker ở lần đầu có đủ hai worker và phục hồi cùng trạng thái. Đây là cách hợp lý để tránh gọi lại tool có tác dụng phụ, nhưng bỏ luôn tình huống chỉ có một worker khỏi dữ liệu học. |
| Discovery | [Discoverer](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/learning/discoverer.py#L254) vẫn đưa câu hỏi vào danh mục mẫu dù mode không có cặp. Nhánh agent orchestration dùng câu hỏi và kết quả, không đòi mọi cặp có nhãn khác nhau. | [Discovery dùng chung với API-Bank](../../scripts/bank_skill_learning.py#L76) lọc còn các bundle có trajectory của mode đó trước khi gọi mẫu gốc. Có thêm ví dụ cặp khác kết quả. Prompt act thực tế chỉ có 5 câu hỏi, dùng yêu cầu đầu hội thoại, thiếu mục đích cụ thể của bước act ở nhiều task. |
| Profiling và refinement | [Profiler](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/learning/profiler.py#L88) cập nhật theo kết quả toàn trajectory. [Pipeline FRAMES](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/scripts/pipeline.py#L495) cấu hình chia nội bộ 50% và có đường đánh giá bằng script thực. | Có gọi pipeline gốc, xác định skill, cập nhật hồ sơ, tinh chỉnh và tổng kết. Hai bản ToolSandbox dùng 31/12 nội bộ, tắt full router eval trong học và đánh giá ứng viên thực trên 13 validation riêng. Ở bản mới 38 kỹ năng ban đầu, 8 lần gộp được áp dụng, kết quả 29 kỹ năng. Không thấy lỗi bỏ qua toàn bộ bước học. |
| Chọn handbook | [Tạo các độ sâu](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/scripts/pipeline.py#L789) và [đọc đúng/sai từ đánh giá thật](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/selection/live_eval.py#L286). | Hàm gốc tạo 81 tổ hợp trên handbook này, 16 tổ hợp giữ ít nhất một kỹ năng ở mỗi mode. Bản mới giới hạn 3 ứng viên theo API-Bank. Dùng đúng hàm chọn live nhưng [gán thành công bằng similarity == 1](../../scripts/finish_control_series.py#L67). Đây là thay thế không phù hợp với ETP. |
| Quyết định và dự phòng | [eval_frames.py](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/orchestration/eval_frames.py#L2135) giữ model từ tool call rồi mới dùng phân tích skill. [WeightedAverageStrategy](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/adapters/stage_router.py#L315) có đường dự phòng nếu thiếu phân tích. | [Router mới](../../scripts/control_ts_skill.py#L57) chỉ xuất mode, weights, instruction. Không có worker được đề xuất trước. [Hàm chung](../../scripts/bank_skill_control.py#L45) từ chối trọng số trống, không dương hoặc sai ID. Một lần sai là dừng episode. Đây là khác biệt quan trọng so với mã gốc. |
| Tính điểm | [Bộ chuyển đổi FRAMES](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/converters/to_stage_router.py) dùng empirical_rate, weighted_avg phân xử điểm gần bằng bằng bậc giá của alias. | Dùng trung bình hậu nghiệm Beta trừ 0,1 nhân USD trung bình, theo API-Bank. Việc dùng Qwen cho nhiều vai trò với quyền tool khác nhau khiến điều kiện chỉ cần có một tool bất kỳ trong [available](../../scripts/control_ts_skill.py#L45) quá lỏng. FRAMES cũng không cung cấp sẵn bộ lọc quyền ToolSandbox. |

## 3. Vì sao kỹ năng mất tác dụng?

| Mode | Task có dữ liệu cũ | Task dùng mode ở nhánh gốc mới | Task có cặp mới | Task vào lập hồ sơ mới |
|---|---:|---:|---:|---:|
| Act | 23 | 19 | 5 | 3 |
| Search | 30 | 29 | 22 | 16 |
| Verify | 0 | 15 | 15 | 10 |
| Answer | 43 | 30 | 30 | 20 |

Bản cũ có thể giữ cả quan sát một worker. Bản mới bỏ 14 task act và 7 task search có đúng một worker có tool. Cả 3 task dùng lập hồ sơ act đều về vị trí, ngày lễ hoặc khoảng cách. Không có thao tác danh bạ hay tin nhắn trong 3 task đó. Đây là hệ quả của độ phủ tập train, bộ lọc cặp và cách chia 31/12. Trong 72 cặp có 5 cặp khác kết quả. Số cặp khác kết quả chỉ là một chỉ báo vì thuật toán vẫn cập nhật hồ sơ khi hai worker cùng đúng hoặc cùng sai.

Ở [độ sâu 1 của mã gốc](https://github.com/jiayuww/SkillOrchestra/blob/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4/skillorchestra/core/handbook.py#L169), mỗi nhóm giữ kỹ năng có ID đứng đầu theo thứ tự chữ cái. Không gộp thống kê tất cả kỹ năng của nhóm. Bản 12 còn hai kỹ năng act là recover_from_permission_block và compute_date_or_distance. Kỹ năng toggle_device_setting đã bị loại. Chỉ criteria_construction của search còn có điểm trung bình Beta khác nhau giữa hai worker.

| Handbook | Kỹ năng phân biệt worker | Native hoàn hảo | Similarity TB | Phát câu trả lời cuối | Dừng vì router sai |
|---|---:|---:|---:|---:|---:|
| 29 | 6/29 | 4/13 | 0,6918 | 6/13 | 0 |
| 20 | 4/20 | 4/13 | 0,6061 | 6/13 | 1 |
| 12 được chọn | 1/12 | 4/13 | 0,4369 | 1/13 | 4 |

Bốn ID đạt tuyệt đối giống hệt nhau, đều là task thiếu thông tin. Ở val1_006, hệ thống không gửi tin nào cho người dùng, vẫn đạt 1. Ngược lại val0_009 đã xóa đúng ID, val0_011 gửi đúng số và nội dung, nhưng điểm native lần lượt chỉ khoảng 0,91 và 0,84. Cả hai bị coi trượt khi chọn. Ở chính hai task đó bản 12 dừng do sai quyết định trước khi gọi tool. Vì chất lượng theo proxy hòa nhau, chi phí thấp nhất thắng. Thời lượng ngắn do dừng sớm có thể trở thành lợi thế. Chưa chấm ETP chính thức cho validation. Không suy ra điểm test của bản 29 từ các quan sát này.

## 4. Kiểm thử offline và trace

- Đã chạy trực tiếp WeightedAverageStrategy gốc với dữ liệu thử. Thiếu phân tích hoặc danh sách rỗng trả về alias có trong tool call. Tổng trọng số 0 cho điểm mặc định 0,5. ID lạ không khớp cho điểm 0 trong phép thử. Các trường hợp này vẫn trả một alias. Dự phòng này cần một tool call hợp lệ và không bảo đảm giải được task.
- Đã tính lại bằng hàm chọn hiện tại trên các quyết định có điểm worker, khớp từng lựa chọn đã lưu. Trong 109 lượt test có hai worker, 64 lượt bằng điểm năng lực, 45 lượt có chênh lệch. Cả 109 chọn worker có chi phí trung bình thấp hơn. Khi giữ mode, trọng số và tập worker rồi tính điểm theo empirical_rate của FRAMES, 64 lượt vẫn hòa, 45 lượt còn lại vẫn ưu tiên worker đã chọn. Không áp bậc giá alias của FRAMES vào tên vai trò ToolSandbox. Đây là kiểm định một bước, không phải chạy lại toàn hệ.
- 15/19 task dừng vì lặp có tên tool cụ thể trong chỉ dẫn cuối mà chỉ worker còn lại của mode được dùng. Đếm theo tên chính xác, không suy diễn các chỉ dẫn không nêu tên. Ở skill_046, worker tra cứu thế giới chỉ có get_current_timestamp, được giao search_messages rồi báo thiếu quyền ba lần. Bản cũ chọn worker dữ liệu cá nhân và gửi được nội dung. Ở skill_027, worker giao dịch không có get_wifi_status hay set_wifi_status, trong khi worker thiết bị có cả hai.
- 27 lỗi đầu ra gồm 13 bộ trọng số toàn 0, 10 bộ rỗng và 4 lỗi ID. Với skill_011 và skill_012, tool đổi tiền đã có kết quả, mode answer và chỉ dẫn trả lời có mặt, nhưng weights rỗng khiến hệ dừng.

## 5. Khuyến nghị trước lần chạy mới

1. Giữ kết quả hiện tại dưới nhãn SkillOrchestra điều chỉnh theo API-Bank. Đóng băng lại quy tắc lựa chọn trước khi xem kết quả test mới. Dùng ETP trên 39 trace validation đã có, phân biệt hành động đã thực hiện với lời nháp. Không chọn theo điểm test.
2. Khôi phục đề xuất worker hợp lệ bên cạnh mode và instruction, dùng trọng số khi phân tích hợp lệ, áp dụng đường dự phòng đã định trước khi thiếu phân tích. Kiểm tra tương thích tool từ schema công khai trước khi xếp hạng. Không dùng tên task, đáp án hoặc quyền ngoài scenario. Giữ giới hạn hiện hành. Đây là thay đổi policy, cần ghi phiên bản cho hai benchmark nếu muốn tuyên bố cùng setting.
3. Giữ quan sát một worker cho discovery và ghi riêng bằng chứng có cặp cho so sánh năng lực. Bổ sung chỉ dẫn tại điểm giao việc vào ví dụ học. Thử trước với handbook đầy đủ đã lưu, sau đó mới cân nhắc học lại từ 43 trace train. Không chuyển thẳng handbook Gemini sang pool có vai trò khác.
4. Kiểm thử các trường hợp weights trống, toàn 0, sai mode, chỉ một worker đủ quyền và không có worker đủ quyền. Chỉ đánh giá biến thể mới trên validation sau khi đã kiểm tra ngoại tuyến. Đã xem trace test nên mọi thay đổi tiếp theo cần công khai là sửa sau phân tích test.

Tái lập kiểm định từ thư mục routerlab với môi trường ToolSandbox và PYTHONPATH của dự án bằng `python -B scripts/audit_skill_handbook_transfer.py`. Script chỉ đọc nguồn, kết quả và xuất ba tệp kiểm định riêng. Không gọi dịch vụ suy luận.
