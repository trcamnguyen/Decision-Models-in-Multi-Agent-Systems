# Kế hoạch triển khai SkillOrchestra cho API-Bank

## Mục tiêu

Bám sát [mục 4 và Algorithm 1](https://arxiv.org/html/2602.19672v1#S4) và [mã nguồn tác giả](https://github.com/jiayuww/SkillOrchestra/tree/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4). Giữ trục so sánh M4–DeepSeek như [Magentic-One](APIBANK_MAGENTIC_CONTROL_VI.md). Dùng DeepSeek V4.1 Flash 1214 cho học và điều phối, Qwen3.5-9B cho các vai trò. Các worker khác prompt nhưng cùng checkpoint, do đó kết quả đo khả năng phân công theo vai trò trên SLM. Chưa kiểm định chuyển giao giữa các họ mô hình như paper.

## Thứ tự và tiêu chí nghiệm thu

1. **explore** chia Train-100 cố định 80/20 bằng split của dự án. Trên 80 task, chạy tuyến gốc với chỉ dẫn trung lập. Ở lần xuất hiện đầu của mỗi mode, phát lại đúng tiền tố trên môi trường mới rồi thay bằng worker còn lại. Chỉ gọi model cho phần thay đổi và hậu tố. Tạo một cặp trajectory cho từng mode quan sát được, ghi chi phí thực tách khỏi tiền tố dùng lại. Không gán kết quả giả cho mode chưa gặp.
2. **learn** chuyển cặp trace thành ExplorationBundle. Chỉ sau khi kết thúc mới tính nhãn proxy bằng việc bao phủ API tham chiếu và có câu trả lời trên Replay. Dùng LearningPipeline chính thức, discovery theo tương phản, nhận diện skill bằng LLM, profile Beta, insight và tối đa 3 vòng refinement. Phân chia nội bộ của pipeline nằm trong 80 mẫu. Chặn nếu thiếu bằng chứng cho worker hoặc không học được skill đủ phân biệt. Không nạp handbook v1, không tạo danh mục skill thủ công.
3. **select** sinh ứng viên theo độ chi tiết từ handbook, loại trùng, đánh giá từng ứng viên trên cùng 20 task giữ riêng bằng proxy và USD thực. Chọn bằng hàm Pareto của tác giả. Nếu cây phẳng, bổ sung bản rút gọn giữ skill được quan sát nhiều nhất mỗi mode. Khóa bản chọn và danh sách task. Không dùng ETP-242 vào chọn cấu hình.
4. **skill** chỉ chạy test với bản được chọn hợp lệ. Mỗi lượt DeepSeek chọn mode, skill đang cần, trọng số và chỉ dẫn. Mã chọn worker tối đa hóa tổng trung bình hậu nghiệm Beta có trọng số trừ 0,1 nhân USD trung bình mỗi lượt worker trong mode. Giữ đủ số lẻ, ghi bảng điểm và xử lý hòa cố định. Với đồng giá SLM, ảnh hưởng của chi phí có thể rất nhỏ. Các mode search, act, verify, answer và cặp vai trò phù hợp là giao diện cho API-Bank. Verify chỉ tạo nháp. Giữ giới hạn 10 action, 6 lượt sinh/action và 30 lượt sinh worker mỗi task, cùng quy tắc lặp của adapter SkillOrchestra hiện tại.
5. **Kiểm thử** dùng phản hồi giả, kiểm tra tiền tố, chi phí, tách tập, trọng số, khóa và luồng upstream. Tách phí phát triển, chọn và test. Từ 160 đến 400 trajectory thực cho 80 task nếu mỗi task dùng 1–4 mode, cộng các lần gọi khi học và 20 × số ứng viên cho validation. Chỉ ghi kết quả chính khi chạy đủ 242 task và hậu kiểm ETP. Không dùng proxy thay ETP.

## Các lựa chọn đã triển khai

- Trong scripts/bank_skill_control.py, thứ tự ID fit đã sắp xếp quyết định mode mở đầu trên 40/80 mẫu. Cứ bốn mẫu, mẫu đầu khởi động bằng verify, mẫu thứ hai dùng search nếu có ToolSearcher hoặc act nếu không có. Hai mẫu còn lại tự chọn hoàn toàn. Model luôn viết chỉ dẫn. Quy tắc này chỉ tăng độ phủ khi khám phá và tắt hẳn ở validation và test. Các lượt sau tự chọn. Sau lần đổi worker đầu tiên trong mỗi nhánh, quyết định mới có thể khác. Chênh lệch kết quả của cặp phản ánh cả ảnh hưởng của các bước sau.
- Trong scripts/bank_skill_learning.py, xáo trộn bằng seed 42 trước khi upstream chia 56/24 để tránh dồn toàn bộ level 3 vào nhóm sau. Discovery nhìn cả 80 kèm tối đa 5 cặp tương phản mỗi mode trong phần minh họa. Profile học trên 56 mẫu. 24 mẫu chỉ dùng làm chẩn đoán nội bộ sau discovery. Khi pipeline cần học lại profile sau split, xóa bộ đếm cũ trước khi đếm lại. 20 task ngoài pipeline mới là tập chọn độc lập với học handbook. Toàn bộ Train-100 từng phục vụ phát triển hệ thống, không dùng để công bố độ chính xác cuối.
- Giữ ứng viên đầy đủ và các bản rút gọn bằng generate_candidates và generate_depth_candidates. Lọc bản thiếu mode và tập skill trùng. Khi có hơn ba bản, lấy bản đầy đủ, bản nhỏ nhất và phần tử giữa các bản rút gọn theo số skill rồi theo tên. Chạy 40–60 lượt validation. Ghi cả biên Pareto và điểm chọn chính thức là tỷ lệ proxy trừ 0,1 nhân USD trung bình mỗi task. Tách khỏi công thức chọn worker dùng USD mỗi lần gọi. Lưu thống kê coverage và số cặp khác kết quả thực tế trong handbook học được. Không suy diễn rằng mọi mode có đủ cặp thành công và thất bại.
- Các file nằm trong runs/apibank/controls_ds_v1. Thư mục explore lưu base và từng nhánh, learn chứa book cùng nhật ký học, select lưu từng ứng viên đã chạy và lựa chọn, test/SkillOrchestra dùng bản khóa. Khi cộng chi phí dùng meter.json hoặc ledger từng lượt. Một trajectory gốc có thể được tham chiếu nhiều lần khi tạo cặp. Không cộng chi phí từ các cặp.
- Kiểm thử dùng dữ liệu giả cho phản hồi dịch vụ. Chưa có handbook học từ inference thật. Trước test cần xem độ phủ theo mode, số quan sát của skill, tỷ lệ chỉ còn prior, chi phí và lỗi dịch vụ. Nếu thiếu profile hoặc skill thì dừng. Không đổi ngầm sang handbook cũ.

## Môi trường offline (PowerShell từ routerlab)

Dùng môi trường có AutoGen AgentChat 0.7.5, checkout SkillOrchestra đúng commit nêu trên và bộ dữ liệu API-Bank trong workspace.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:PYTHONUTF8='1'
$env:PYTHONPATH='src;scripts;../.codex-tmp/SkillOrchestra;runs/apibank/venv/Lib/site-packages'
$py='../.codex-tmp/toolsandbox-native/Scripts/python.exe'
& $py -B scripts/run_bank_controls.py --stage magentic
& $py -B scripts/estimate_bank_controls.py
& $py -B scripts/run_bank_controls.py --stage explore
& $py -B -m unittest discover -s tests -p test_bank_controls.py
```

Các bước thu thập cần phê duyệt riêng. Chạy theo đúng thứ tự explore → learn → select → skill, dùng cùng thư mục controls_ds_v1 và trần USD cộng dồn với Magentic-One. Mặc định chỉ kiểm tra offline. Không tự chạy tiếp sang giai đoạn sau.
