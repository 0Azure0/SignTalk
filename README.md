# SignTalk

SignTalk nhận diện một số ký hiệu bằng MediaPipe và mô hình phân loại đã huấn luyện. Giao diện web chạy bằng Flask; camera được mở trong trình duyệt và khung hình được gửi tới máy chủ cục bộ để phân tích.

## Chạy ứng dụng

1. Cài Python 3.9–3.11 và tạo môi trường ảo nếu cần.
2. Cài các thư viện:

   ```bash
   pip install -r requirements.txt
   ```

3. Trên Windows, khởi chạy `bat/App/run.bat` (yêu cầu môi trường ảo tại `.venv`); file này thiết lập admin trước khi chạy máy chủ. Trên nền tảng khác, chạy `python scripts/admin_setup.py` một lần để thiết lập admin, sau đó khởi chạy `python main.py`.

4. Mở `http://127.0.0.1:5000` bằng Chrome hoặc Edge, sau đó chọn **Bật camera** và cấp quyền truy cập.

## Cập nhật mã nguồn lên GitHub (Windows)

Chạy `CapNhatGitHub.bat` ở thư mục gốc để tự động thêm các thay đổi, tạo commit và push lên nhánh hiện tại. Script bỏ qua file video, file ảnh và tài liệu tham khảo có tên chứa `ThamKhao`; cần cài Git và cấu hình quyền push tới remote trước.

### Truy cập bằng tên miền cố định

`bat/App/Start_SignTalk_Tunnel.bat` dùng Cloudflare Tunnel đã tạo sẵn để đưa ứng dụng lên `https://signtalk.com.vn`. Tên miền `signtalk.com.vn` cần được thêm vào Cloudflare và nameserver tại nhà đăng ký tên miền cần trỏ về Cloudflare. Cần hoàn tất cấu hình một lần trước khi chạy file BAT:

1. Mở Command Prompt trên máy đã cài `cloudflared` và đăng nhập Cloudflare:

   ```bat
   cloudflared tunnel login
   cloudflared tunnel create signtalk
   cloudflared tunnel route dns signtalk signtalk.com.vn
   ```

   Lệnh `tunnel create` in ra UUID của tunnel và tạo file thông tin xác thực trong `%USERPROFILE%\.cloudflared\`. Ghi lại UUID đó.

2. Tạo file `%USERPROFILE%\.cloudflared\config.yml`, thay `<UUID>` và `<ten-windows>` bằng giá trị tương ứng trên máy:

   ```yaml
   tunnel: <UUID>
   credentials-file: C:\Users\<ten-windows>\.cloudflared\<UUID>.json

   ingress:
     - hostname: signtalk.com.vn
       service: http://127.0.0.1:5000
     - service: http_status:404
   ```

3. Khởi động ứng dụng bằng `bat/App/run.bat`, sau đó chạy `bat/App/Start_SignTalk_Tunnel.bat`. Giữ cả hai cửa sổ mở khi sử dụng; địa chỉ truy cập cố định là `https://signtalk.com.vn`.

Tunnel chỉ hoạt động khi máy tính đang bật, có Internet và ứng dụng SignTalk đang chạy. Tên miền công khai cho phép người khác truy cập ứng dụng của bạn.

Nếu chưa có `config.yml`, `bat/App/Start_SignTalk_Tunnel.bat` sẽ cho chọn tunnel tạm thời với URL ngẫu nhiên `trycloudflare.com` để thử, hoặc thoát để cấu hình tên miền cố định. URL tạm không phải `signtalk.com.vn` và sẽ đổi khi khởi động lại; người có URL có thể truy cập website.

Camera chỉ hoạt động khi được mở trong ngữ cảnh an toàn (localhost hoặc HTTPS). Khung hình được xử lý bởi ứng dụng SignTalk đang chạy trên máy của bạn. Trên điện thoại, bấm **Đổi camera** khi camera đang bật để chuyển giữa camera trước và camera sau.
Để MediaPipe bắt được tay ổn định, dùng ánh sáng đủ rõ, tránh ngược sáng và đưa bàn tay lại gần camera nhưng vẫn nằm trọn trong khung hình. Ứng dụng yêu cầu camera tối đa 1280×720 nếu thiết bị hỗ trợ; trình duyệt có thể chọn độ phân giải thấp hơn theo khả năng camera.
Trên thiết bị cảm ứng, frame gửi lên máy chủ được giữ tối đa 960×720 với nén JPEG chất lượng cao hơn để giảm mất chi tiết do camera điện thoại; thiết bị không cảm ứng dùng khung tối đa 640×480.

Khởi động bằng `bat/App/run.bat` để thiết lập admin. Lần đầu, BAT yêu cầu nhập username và mật khẩu (mật khẩu được nhập ẩn); mật khẩu được lưu dưới dạng băm trong `data/users.sqlite3`. Những lần sau, nhấn Enter để bỏ qua hoặc nhập mật khẩu mới hai lần để đổi. Sau đó, chọn **Đăng ký** để tạo tài khoản thường. Chỉ tài khoản admin mới được vào trang **Quản trị** để chọn model và cấu hình VietQR. Đặt `SIGNTALK_SECRET_KEY` thành một giá trị bí mật cố định nếu cần giữ phiên đăng nhập ổn định sau khi khởi động lại ứng dụng.

## Nhận diện theo thời gian thực

Sau khi bật camera, SignTalk cập nhật kết quả ngay khi nhận diện được ký hiệu và tự động tiếp tục quét. Nếu phát hiện khuôn mặt nhưng không thấy bàn tay, ứng dụng theo dõi vị trí khuôn mặt; khi vị trí ổn định khoảng 1,8 giây, kết quả hiển thị **Đứng yên**. Khi người trong khung hình di chuyển, ứng dụng tiếp tục theo dõi và cập nhật trạng thái.

Trong thẻ **Nhận diện ký hiệu**, bật **Đọc kết quả** để phát âm thanh sau khi nhận diện ổn định; không cần đợi kết thúc cử chỉ. Nếu `audio/<nhãn>.mp3` tồn tại, SignTalk phát file thu sẵn đó; nhãn chưa có file sẽ dùng giọng tiếng Việt `vi-VN` của trình duyệt làm dự phòng. Tên file phải khớp với nhãn nội bộ trong `utils/strings.py` (không cần khớp chữ hoa/thường). Tắt tùy chọn để im lặng; trạng thái được lưu riêng theo tài khoản trên trình duyệt hiện tại.

### Dịch chuỗi ký hiệu thành câu (thử nghiệm)

Mỗi cử chỉ được nhận diện ổn định sẽ được thêm vào danh sách **Ghép ký hiệu thành câu**. Sau khi ký xong, chọn **Dịch thành câu** để tìm câu tiếng Việt gần nhất trong cặp dữ liệu `VSL10k.txt` và `Vie10k.txt` tại [`Parallel-Corpus-Vie-VSL-main/`](./Parallel-Corpus-Vie-VSL-main/). Hai tệp cần có cùng số dòng; mỗi dòng VSL được căn với dòng tiếng Việt tương ứng. Chọn **Xóa câu** để bắt đầu lại.

Đây là tra cứu câu gần nhất, không phải mô hình dịch tổng quát. Kết quả chỉ xuất hiện khi chuỗi đủ gần với dữ liệu; mức tương đồng hiển thị không phải xác suất đúng. Chất lượng còn phụ thuộc vào độ chính xác của nhận diện từng ký hiệu và cách diễn đạt trong corpus. Corpus được cung cấp cho mục đích nghiên cứu/giáo dục; vui lòng ghi nhận nguồn theo README đi kèm khi tái sử dụng dữ liệu.

## Hướng dẫn và video mẫu

Chọn **Tra cứu từ vựng** trong thanh điều hướng để mở thư viện từ vựng trong `utils/strings.py` cùng video mẫu tương ứng trong `Video_mau/`. Có thể tìm từ, lọc từ đã có/chưa có video, chọn hiển thị 2, 3 hoặc 4 video trên mỗi hàng (mặc định 2), thêm nhiều file `.mp4` cho một từ rồi chọn clip muốn xem. Video mẫu luôn phát ở chế độ tắt tiếng. Từ chưa có video sẽ hiện trạng thái **Video mẫu sẽ bổ sung sau**.

## Đánh giá và đóng góp

Trang **Đánh giá** cho phép mỗi tài khoản chấm từ 1 đến 5 sao, gửi nhận xét và cập nhật đánh giá của mình; đánh giá được lưu trong `data/users.sqlite3`.

Trang **Đóng góp** cung cấp chế độ chuyển khoản bằng mã QR VietQR. Người dùng cần đăng nhập; admin có thể cấu hình tài khoản nhận tiền trong trang **Quản trị** sau khi ứng dụng khởi động.

### Các thông tin cần chuẩn bị

- Mã ngân hàng VietQR, ví dụ mã Vietcombank là `VCB`.
- Số tài khoản nhận tiền, chỉ nhập số tài khoản, không nhập khoảng trắng hay dấu gạch ngang.
- Tên chủ tài khoản hoặc tên hiển thị trên tài khoản nhận tiền.

### Cấu hình khi chạy trên máy Windows

Chạy file BAT từ thư mục gốc SignTalk:

```bat
.\bat\App\run.bat
```

Lần đầu chạy, nhập username admin (3–32 ký tự) và mật khẩu mới (8–128 ký tự) hai lần. Mật khẩu không hiển thị khi nhập. Nếu cơ sở dữ liệu đã có admin, nhấn Enter ở lời nhắc mật khẩu để tiếp tục mà không đổi; muốn đổi thì nhập mật khẩu mới và xác nhận lại. BAT gọi `scripts/admin_setup.py` để thực hiện thao tác an toàn với SQLite. Đăng nhập admin và mở **Quản trị** để chọn model, nhập ba thông tin VietQR hoặc để trống cả ba. Cấu hình được lưu trong SQLite; lựa chọn model mặc định là **Model 2**. Model 2 cần có `models/vsl_temporal_model.pkl`; nếu thiếu tệp, hãy chọn Model 1 ở trang quản trị cho đến khi khôi phục tệp. Người dùng đang mở trang cần tải lại sau khi admin đổi model.

Thống kê trong trang admin là số lượt tải thành công các trang chính trong 24 giờ, 7 ngày và 30 ngày gần nhất; mỗi lần tải trang được tính riêng, không phải số người dùng duy nhất. Hệ thống không lưu IP và tự xóa dữ liệu lượt truy cập cũ hơn 30 ngày.

Thông tin ngân hàng chỉ hiển thị trong trang admin và được lưu trong `data/users.sqlite3`. Không chia sẻ file cơ sở dữ liệu hoặc đưa thông tin tài khoản vào mã nguồn/commit. Có thể đặt `SIGNTALK_DATABASE_PATH` để lưu SQLite ở một đường dẫn khác có sao lưu.

### Cấu hình khi triển khai công khai

Nếu ứng dụng chạy qua Cloudflare Tunnel, cấu hình tài khoản admin một lần trên máy chủ, sau đó giữ ứng dụng và tunnel hoạt động. Người đóng góp truy cập trang **Đóng góp** trên địa chỉ HTTPS để QR được tạo.

Vercel hiện dùng SQLite trong `/tmp`, vùng lưu trữ tạm thời của serverless; dữ liệu admin và cấu hình có thể mất khi instance thay đổi. Muốn cấu hình bền vững trên Vercel cần gắn một cơ sở dữ liệu lưu trữ bền vững, việc này chưa được thiết lập trong dự án.

### Cách người dùng thực hiện chuyển khoản

1. Mở SignTalk và đăng nhập.
2. Chọn **Đóng góp** trong thanh điều hướng.
3. Nhập **Số tiền (VND)** bằng số nguyên dương, không dùng dấu chấm hoặc dấu phẩy. Ví dụ: `50000`.
4. Nhập **Nội dung chuyển khoản**. Trường này bắt buộc và tối đa 500 ký tự. Ví dụ: `Ung ho SignTalk`.
5. Chọn **Tạo mã QR đóng góp**.
6. Kiểm tra kỹ số tiền, tên người nhận và nội dung hiển thị dưới QR.
7. Mở ứng dụng ngân hàng hỗ trợ VietQR, quét mã rồi xác nhận giao dịch trong ứng dụng ngân hàng.

Mã QR được lấy trực tiếp từ dịch vụ `img.vietqr.io`. SignTalk gửi số tiền và nội dung chuyển khoản tới dịch vụ tạo QR; không gửi mật khẩu, mã OTP, thông tin thẻ hay nội dung đăng nhập tới VietQR.

### Ý nghĩa dữ liệu đang lưu

Mỗi lần nhấn tạo QR, ứng dụng ghi một bản ghi vào bảng `contributions` trong `data/users.sqlite3` với tài khoản tạo QR, số tiền và nội dung. Tổng số lượt và tổng số tiền trên trang là tổng các lượt tạo QR, **không phải số tiền đã nhận**. Cấu hình admin và thông tin VietQR cũng nằm trong SQLite này.

SignTalk hiện không tích hợp webhook, API tra soát hay callback của ngân hàng nên không thể tự xác nhận tài khoản đã nhận tiền, tránh trùng giao dịch hoặc đánh dấu trạng thái đã thanh toán. Quản trị viên cần đối soát qua sao kê ngân hàng khi cần xác nhận thực tế.

### Kiểm tra sau cấu hình

1. Đăng nhập bằng tài khoản admin và lưu đủ ba thông tin VietQR ở trang **Quản trị**.
2. Đăng nhập tài khoản người dùng hợp lệ.
3. Mở trang **Đóng góp**. Khi cấu hình đã lưu, trang không hiển thị cảnh báo máy chủ chưa được cấu hình.
4. Nhập số tiền và nội dung hợp lệ, chọn tạo QR.
5. Kiểm tra QR hiển thị đúng tên chủ tài khoản, số tiền và nội dung.
6. Dùng ứng dụng ngân hàng quét QR ở môi trường thử nghiệm và **không xác nhận chuyển khoản nếu chưa muốn gửi tiền thật**.

### Xử lý lỗi thường gặp

- **“Chưa cấu hình tài khoản nhận tiền VietQR”**: đăng nhập admin, kiểm tra và lưu đủ ba mục VietQR trong trang **Quản trị**.
- **Trang Đóng góp không hiển thị QR**: đăng nhập lại để xác nhận phiên CSRF, nhập số tiền lớn hơn `0`, nhập nội dung không rỗng và tối đa 500 ký tự.
- **QR hiển thị sai tên hoặc sai tài khoản**: dừng sử dụng, kiểm tra lại ba mục VietQR trong trang **Quản trị**.
- **Không tải được ảnh QR**: kiểm tra kết nối Internet, firewall/proxy và việc truy cập `https://img.vietqr.io`.
- **QR chạy trên máy tính cục bộ nhưng người dùng khác không quét được**: QR không phụ thuộc địa chỉ máy chủ; vấn đề thường do thiếu Internet, dịch vụ VietQR bị chặn hoặc tài khoản ngân hàng chưa nhận diện được QR. Bản thân máy chủ SignTalk vẫn cần chạy và truy cập công khai khi người dùng ở ngoài mạng.

## Ký hiệu được hỗ trợ

Các nhãn được cấu hình trong `utils/strings.py`; tập dữ liệu hiện có gồm địa chỉ, ghen tị, nhập khẩu, tham ăn và xin lỗi. Độ chính xác phụ thuộc vào mô hình trong thư mục `models/` và điều kiện camera.

## Thu thập dữ liệu và huấn luyện

Đặt video theo cấu trúc train/validation/test, mỗi tập có thư mục con theo ký hiệu và tên lớp phải khớp với tên lớp trong ứng dụng:

```text
Videos_Train/
├── Dia_chi/
│   ├── 01.mp4
│   ├── 02.mp4
│   └── 03.mp4
├── Ghen_ti/
│   ├── 01.mp4
│   └── 02.mp4
└── Xin_loi/
    └── 01.mp4

Videos_Validation/
├── Dia_chi/
└── Ghen_ti/

Videos_Test/
├── Dia_chi/
└── Ghen_ti/
```

Hiện tại, các lệnh train và cache chỉ sử dụng `Videos_Train/`. `Videos_Validation/` dành cho đánh giá trong quá trình phát triển; `Videos_Test/` dành cho đánh giá cuối cùng. Hai tập này không được tự động trộn vào dữ liệu train. Chúng không bắt buộc phải có video, vì vậy `Videos_Test/` có thể để trống và bổ sung video sau này mà không ảnh hưởng đến train/cache.

Mỗi video nên ghi một lần thực hiện riêng của đúng một ký hiệu. Đặt tên `01.mp4`, `02.mp4`, `03.mp4`... **bên trong thư mục ký hiệu tương ứng**; không dùng lại tên file trong cùng thư mục vì file mới có thể ghi đè file cũ. Tên file không quyết định nhãn, tên thư mục mới là nhãn. Nên quay đa dạng người thực hiện, khoảng cách, ánh sáng và nền.

Huấn luyện sẽ tự đọc tất cả video trong `Videos_Train/<tên_lớp>/`, lấy mẫu khung hình và chỉ giữ khung hình MediaPipe phát hiện được bàn tay. Video không đọc được hoặc không phát hiện tay ở khung hình nào sẽ bị bỏ qua và ghi log `[SKIP]`; nếu cả lớp không còn video dùng được, lớp đó cũng được loại khỏi lần train. Nếu không còn mẫu nào dùng được, train dừng với lỗi rõ ràng. Nếu một lớp có video, video là nguồn dữ liệu cho lớp đó; file `.npy` cùng tên được bỏ qua để tránh đếm trùng. Các lớp không có video tiếp tục dùng `.npy` trong `data/`.

Chạy:

```bash
python training/Model_1_Frame/train.py --model_name vsl_model
```

Mặc định xử lý mỗi khung hình thứ hai; có thể chỉnh bằng `--step 1` (mọi khung hình) hoặc `--step 3`. Quy trình train chuẩn hóa kích thước/vị trí bàn tay, cân bằng trọng số các lớp và đánh giá bằng 5-fold chia theo nhóm; toàn bộ frame từ một video được giữ trong cùng một fold. Log hiển thị tiến độ, thời gian, Accuracy và Macro F1 từng fold, cùng báo cáo tổng hợp OOF; sau đó model cuối được train trên toàn bộ dữ liệu. Báo cáo được lưu cạnh model, ví dụ `models/vsl_model_report.txt`. Chạy lại lệnh train để tạo báo cáo cho model 1 hiện tại; model này là phân loại từng khung hình, chưa học chuỗi chuyển động.

Để tránh xử lý video mỗi lần train, chuyển video của từng lớp thành `.npy` một lần. Nếu file đích chưa tồn tại:

```bash
python scripts/video_to_data.py --input "Videos_Train/Dia_chi" --pose_name "Dia_chi" --step 2
```

Lặp lại lệnh cho các lớp cần cache. Nếu `data/<tên_lớp>.npy` đã tồn tại và muốn giữ dữ liệu trong đó, thêm `--append` để nối mẫu video vào; công cụ sẽ từ chối ghi đè nếu không chỉ rõ `--append` hoặc `--overwrite`. Chỉ chuyển mỗi video một lần khi dùng `--append`; chạy lại trên cùng video sẽ thêm mẫu trùng lặp. Sau khi cache xong, train chỉ từ `.npy`:

```bash
python training/Model_1_Frame/train.py --model_name vsl_model --data_only
```

Khi thêm lớp mới, chỉ cần chuyển video của lớp đó thành `data/<lớp_mới>.npy`, rồi chạy lại lệnh train với `--data_only`. Các `.npy` cũ được dùng lại; không cần trích đặc trưng lại từ video cũ.

Các file train model 1 được gom trong `training/Model_1_Frame/`: `train.py`, `Cache_Videos_To_NPY.bat` và `Train_From_NPY.bat`. Trên Windows, chạy `training/Model_1_Frame/Cache_Videos_To_NPY.bat` để chuyển các lớp video chưa cache trong `Videos_Train/` sang `data/<lớp>.npy`, sau đó chạy `training/Model_1_Frame/Train_From_NPY.bat` để train chỉ từ `.npy`. File đánh dấu theo từng lớp trong `processed/video_npy_cache/` giúp lần chạy sau bỏ qua các lớp đã cache và xử lý các lớp mới. Nếu thêm video vào một lớp đã cache, cần xóa marker của lớp đó trước khi cache lại; việc này sẽ nối lại toàn bộ video lớp đó nên có thể tạo mẫu trùng lặp.

### Thử nghiệm keypoint chuỗi thời gian

`training/Model_2_Temporal/train_sequence.py` là trainer thử nghiệm độc lập cho các file dạng `(frames, 76, 3)` trong `processed/keypoints_splited/train/` và `processed/keypoints_splited/test/`. Script nội suy mỗi chuỗi về 16 frame, train bộ phân loại tuyến tính riêng và lưu model thử nghiệm tại `models/vsl_test1.pkl`; báo cáo từng lớp nằm ở `models/vsl_test1_report.txt`. Artifact này không tương thích với model 86 đặc trưng đang dùng trong ứng dụng, nên không phải model 2 mà ứng dụng hiện chọn.

```bash
python training/Model_2_Temporal/train_sequence.py
```

### Huấn luyện mô hình chuỗi cho ứng dụng

`training/Model_2_Temporal/train_temporal_model.py` dùng cùng bộ đặc trưng 86 chiều mà camera đang gửi, giữ vị trí cổ tay tương đối và chuyển động giữa các frame, rồi nội suy mỗi video thành chuỗi 12 frame. Mỗi video trong `Videos_Train/<tên_lớp>/` là một mẫu độc lập; trainer đánh giá bằng cross-validation theo video trước khi lưu `models/vsl_temporal_model.pkl` và báo cáo tại `models/vsl_temporal_model_report.txt`.

```bash
python training/Model_2_Temporal/prepare_temporal_data.py --video-dir Videos_Train --cache-dir processed/temporal_video_cache
python training/Model_2_Temporal/prepare_temporal_data.py --video-dir Videos_Validation --cache-dir processed/temporal_video_cache/validation
python training/Model_2_Temporal/prepare_temporal_data.py --video-dir Videos_Test --cache-dir processed/temporal_video_cache/test
python training/Model_2_Temporal/train_temporal_model.py --overwrite
```

Khi chạy thủ công với model đã có, hãy sao lưu `models/vsl_temporal_model.pkl` trước khi dùng `--overwrite`; BAT train thực hiện sao lưu tự động.

Quy trình gồm hai bước. Chạy `training/Model_2_Temporal/Prepare_Temporal_Data.bat` (hoặc `prepare_temporal_data.py`) lần đầu và sau khi thêm, xóa hoặc sửa video. BAT chuẩn bị cache riêng cho `Videos_Train/`, `Videos_Validation/` và `Videos_Test/` trong `processed/temporal_video_cache/`; video không đổi được dùng lại, chỉ video mới/thay đổi mới cần đọc và trích đặc trưng. Sau đó, chạy `training/Model_2_Temporal/Train_Temporal_Model.bat` (hoặc `train_temporal_model.py`) để đánh giá trên validation, train model cuối bằng train + validation, rồi đánh giá độc lập trên test. `Videos_Test/` tuyệt đối không tham gia chọn model hay huấn luyện. Trainer kiểm tra từng cache có khớp thư mục video nguồn hay không và báo cần chuẩn bị lại nếu cache thiếu/cũ. Các file Model 2, gồm `prepare_temporal_data.py`, `temporal_cache.py`, `train_temporal_model.py`, BAT hai bước và `train_sequence.py` (trainer thử nghiệm riêng), được gom trong `training/Model_2_Temporal/`. Model 2 không dùng các file `.npy` trong `data/` hoặc cache của Model 1. Nếu model đã tồn tại, BAT train sẽ hỏi xác nhận và sao lưu model cũ vào `models/backups/` trước khi train.

Mặc định bước chuẩn bị xử lý mỗi 8 frame và thu nhỏ video tối đa còn 1280 px. Thêm `--force` khi cần dựng lại toàn bộ cache. Model 2 là model chuỗi thời gian và được chọn mặc định; quản trị viên có thể đổi qua trang **Quản trị**. Các nhãn không có trong model chuỗi tiếp tục dùng kết quả của model từng frame. Độ chính xác của hai model nên được đánh giá trên cùng tập kiểm thử trước khi chọn model triển khai.

Trên Windows PowerShell, bật thử nghiệm trong cùng cửa sổ dùng để chạy ứng dụng:

```powershell
python main.py
```

Đánh giá cross-validation chỉ dùng `Videos_Train/`; validation được báo cáo riêng trước khi thêm vào lần fit cuối. Tên lớp ở các split được căn chỉnh với nhãn mà Model 1 có thể xuất ra; lớp không tồn tại trong Model 1 sẽ bị loại và ghi cảnh báo vì ứng dụng không thể chuyển nhãn đó sang Model 2. Báo cáo cuối ghi riêng metrics train-CV, validation và test. Test hiện có ít lớp/video nên metrics của nó chỉ mang tính kiểm tra ban đầu, không đủ đại diện để khẳng định độ chính xác tổng quát. Việc gộp validation vào model cuối có thể tăng dữ liệu học, nhưng không đảm bảo accuracy sẽ tăng; hãy bổ sung nhiều video đa dạng và giữ test độc lập trước khi đánh giá model.