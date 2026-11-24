#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dwmapi.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <winrt/Windows.Graphics.DirectX.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <stdexcept>
#include <thread>
#include <vector>

namespace {
constexpr int width = 1136;
constexpr int height = 640;
namespace capture = winrt::Windows::Graphics::Capture;
namespace directx = winrt::Windows::Graphics::DirectX;
using winrt::com_ptr;

struct OwnedWindow {
    DWORD pid{};
    HWND window{};
};

BOOL CALLBACK find_window(HWND window, LPARAM data) {
    auto& target = *reinterpret_cast<OwnedWindow*>(data);
    DWORD pid{};
    GetWindowThreadProcessId(window, &pid);
    wchar_t title[32]{};
    if (pid == target.pid && IsWindowVisible(window) && !IsIconic(window)
        && GetWindowTextW(window, title, ARRAYSIZE(title)) > 0 && std::wcscmp(title, L"Counter-Strike 2") == 0) {
        if (target.window)
            return FALSE;
        target.window = window;
    }
    return TRUE;
}

D3D11_BOX client_box(HWND window, int content_width, int content_height) {
    RECT client{}, bounds{};
    POINT origin{};
    if (!GetClientRect(window, &client) || client.right != width || client.bottom != height
        || !ClientToScreen(window, &origin))
        throw std::runtime_error("exact 1136 by 640 client required");
    if (content_width == width && content_height == height)
        return {0, 0, 0, width, height, 1};
    auto has_exact_size = [&]() {
        return bounds.right - bounds.left == content_width && bounds.bottom - bounds.top == content_height;
    };
    if (FAILED(DwmGetWindowAttribute(window, DWMWA_EXTENDED_FRAME_BOUNDS, &bounds, sizeof(bounds)))
        || !has_exact_size()) {
        if (!GetWindowRect(window, &bounds) || !has_exact_size())
            throw std::runtime_error("capture texture cannot be mapped to the known client");
    }
    const LONG x = origin.x - bounds.left;
    const LONG y = origin.y - bounds.top;
    if (x < 0 || y < 0 || x + width > content_width || y + height > content_height)
        throw std::runtime_error("client rectangle lies outside capture content");
    return {static_cast<UINT>(x), static_cast<UINT>(y), 0, static_cast<UINT>(x + width),
            static_cast<UINT>(y + height), 1};
}

struct PictureStats {
    uint64_t fingerprint = UINT64_C(14695981039346656037);
    int changed{};
    int center_changed{};
    int left = width;
    int top = height;
    int right{};
    int bottom{};
    unsigned maximum{};
};

struct ClockState {
    int frame{};
    int tick{};
    float time{};
    bool operator==(const ClockState&) const = default;
};

struct ClockInterval {
    ClockState state;
    int64_t first_ns{};
    int64_t last_ns{};
    unsigned reads{};
};

int64_t counter_ns(LARGE_INTEGER frequency) {
    LARGE_INTEGER counter{};
    QueryPerformanceCounter(&counter);
    return counter.QuadPart / frequency.QuadPart * 1000000000LL
        + counter.QuadPart % frequency.QuadPart * 1000000000LL / frequency.QuadPart;
}

bool read_clock(HANDLE process, uintptr_t address, ClockState& state) {
    uint8_t bytes[72]{};
    SIZE_T count{};
    if (!ReadProcessMemory(process, reinterpret_cast<void*>(address), bytes, sizeof(bytes), &count)
        || count != sizeof(bytes))
        return false;
    std::memcpy(&state.frame, bytes + 4, sizeof(state.frame));
    std::memcpy(&state.time, bytes + 0x30, sizeof(state.time));
    std::memcpy(&state.tick, bytes + 0x44, sizeof(state.tick));
    return std::isfinite(state.time);
}

void observe_clock(std::stop_token stop, HANDLE process, uintptr_t address,
                   LARGE_INTEGER frequency, std::vector<ClockInterval>& result, bool& failed) {
    int unstable_frame = -1;
    while (!stop.stop_requested()) {
        ClockState first{}, second{};
        const auto begin = counter_ns(frequency);
        if (!read_clock(process, address, first) || !read_clock(process, address, second)) {
            failed = true;
            return;
        }
        const auto end = counter_ns(frequency);
        if (first == second && first.frame != unstable_frame) {
            if (!result.empty() && first.frame < result.back().state.frame) {
                failed = true;
                return;
            }
            if (result.empty() || first.frame != result.back().state.frame) {
                result.push_back({first, end, begin, 1});
            } else if (first == result.back().state) {
                result.back().last_ns = begin;
                ++result.back().reads;
            } else {
                unstable_frame = first.frame;
                result.pop_back();
            }
        }
        const auto next = begin + 400000;
        while (counter_ns(frequency) < next && !stop.stop_requested())
            SwitchToThread();
    }
}

PictureStats measure(const D3D11_MAPPED_SUBRESOURCE& map, std::vector<uint8_t>& previous, bool first) {
    PictureStats result{};
    for (int y = 0; y < height; ++y) {
        const auto* line = static_cast<const uint8_t*>(map.pData) + y * map.RowPitch;
        for (int x = 0; x < width; ++x) {
            size_t destination = (static_cast<size_t>(y) * width + x) * 3;
            unsigned delta = 0;
            for (int k = 0; k < 3; ++k) {
                uint8_t value = line[x * 4 + k];
                result.fingerprint = (result.fingerprint ^ value) * UINT64_C(1099511628211);
                result.maximum = std::max(result.maximum, static_cast<unsigned>(value));
                if (!first)
                    delta = std::max(delta, static_cast<unsigned>(abs(int(value) - int(previous[destination + k]))));
                previous[destination + k] = value;
            }
            if (delta > 8) {
                ++result.changed;
                result.center_changed += x >= 200 && x < 1090 && y >= 280 && y < 570;
                result.left = std::min(result.left, x);
                result.top = std::min(result.top, y);
                result.right = std::max(result.right, x + 1);
                result.bottom = std::max(result.bottom, y + 1);
            }
        }
    }
    return result;
}

void verify_process(const OwnedWindow& owned, HANDLE process) {
    DWORD actual{};
    GetWindowThreadProcessId(owned.window, &actual);
    if (actual != owned.pid || !IsWindowVisible(owned.window) || IsIconic(owned.window)
        || WaitForSingleObject(process, 0) != WAIT_TIMEOUT)
        throw std::runtime_error("owned capture window changed or exited");
}

void observe(const OwnedWindow& owned, unsigned wall_ms, uintptr_t clock_address) {
    winrt::init_apartment(winrt::apartment_type::multi_threaded);
    const DWORD process_access = SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | (clock_address ? PROCESS_VM_READ : 0);
    winrt::handle process(OpenProcess(process_access, FALSE, owned.pid));
    if (!process)
        winrt::throw_last_error();
    wchar_t image[32768]{};
    DWORD image_length = ARRAYSIZE(image);
    if (!QueryFullProcessImageNameW(process.get(), 0, image, &image_length))
        winrt::throw_last_error();
    auto* filename = std::wcsrchr(image, static_cast<wchar_t>(92));
    if (!filename || _wcsicmp(filename + 1, L"cs2.exe") != 0)
        throw std::runtime_error("exact CS2 executable required");
    verify_process(owned, process.get());

    com_ptr<ID3D11Device> device;
    com_ptr<ID3D11DeviceContext> context;
    winrt::check_hresult(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, device.put(), nullptr, context.put()));
    com_ptr<::IInspectable> interop_device;
    winrt::check_hresult(CreateDirect3D11DeviceFromDXGIDevice(device.as<IDXGIDevice>().get(), interop_device.put()));
    auto runtime_device = interop_device.as<directx::Direct3D11::IDirect3DDevice>();
    auto factory = winrt::get_activation_factory<capture::GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
    capture::GraphicsCaptureItem item{nullptr};
    winrt::check_hresult(factory->CreateForWindow(owned.window, winrt::guid_of<capture::GraphicsCaptureItem>(),
        winrt::put_abi(item)));
    const auto size = item.Size();
    const auto box = client_box(owned.window, size.Width, size.Height);
    auto pool = capture::Direct3D11CaptureFramePool::CreateFreeThreaded(
        runtime_device, directx::DirectXPixelFormat::B8G8R8A8UIntNormalized, 4, size);
    auto session = pool.CreateCaptureSession(item);
    session.IsCursorCaptureEnabled(false);

    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = width;
    desc.Height = height;
    desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
    desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    com_ptr<ID3D11Texture2D> staging;
    winrt::check_hresult(device->CreateTexture2D(&desc, nullptr, staging.put()));
    std::vector<uint8_t> previous(width * height * 3);
    LARGE_INTEGER frequency{};
    QueryPerformanceFrequency(&frequency);
    HANDLE input = GetStdHandle(STD_INPUT_HANDLE);
    if (GetFileType(input) != FILE_TYPE_PIPE)
        throw std::runtime_error("an owned parent pipe is required");
    bool clock_failed = false;
    std::vector<ClockInterval> clock_intervals;
    std::jthread clock_worker;
    if (clock_address)
        clock_worker = std::jthread(observe_clock, process.get(), clock_address, frequency,
                                   std::ref(clock_intervals), std::ref(clock_failed));
    session.StartCapture();
    printf("{\"ready\":true,\"pid\":%lu,\"width\":%d,\"height\":%d,\"qpc_frequency\":%lld}\n",
           owned.pid, width, height, frequency.QuadPart);
    fflush(stdout);
    const auto deadline = GetTickCount64() + wall_ms;
    bool first = true;
    int frame_count = 0;
    while (GetTickCount64() < deadline) {
        if (!PeekNamedPipe(input, nullptr, 0, nullptr, nullptr, nullptr))
            break;
        auto frame = pool.TryGetNextFrame();
        if (!frame) {
            Sleep(1);
            continue;
        }
        verify_process(owned, process.get());
        const auto content = frame.ContentSize();
        auto current_box = client_box(owned.window, content.Width, content.Height);
        if (content.Width != size.Width || content.Height != size.Height
            || current_box.left != box.left || current_box.top != box.top)
            throw std::runtime_error("owned client size or crop changed");
        const auto clock = frame.SystemRelativeTime().count();
        LARGE_INTEGER observed{};
        QueryPerformanceCounter(&observed);
        auto access = frame.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        com_ptr<ID3D11Texture2D> source;
        winrt::check_hresult(access->GetInterface(__uuidof(ID3D11Texture2D), source.put_void()));
        context->CopySubresourceRegion(staging.get(), 0, 0, 0, 0, source.get(), 0, &box);
        D3D11_MAPPED_SUBRESOURCE map{};
        winrt::check_hresult(context->Map(staging.get(), 0, D3D11_MAP_READ, 0, &map));
        const auto stats = measure(map, previous, first);
        context->Unmap(staging.get(), 0);
        printf("{\"present_100ns\":%lld,\"received_qpc\":%lld,\"fingerprint\":\"%016llX\","
               "\"changed_gt8\":%d,\"lower_center_changed_gt8\":%d,\"bounds\":[%d,%d,%d,%d],\"maximum\":%u}\n",
               clock, observed.QuadPart, static_cast<unsigned long long>(stats.fingerprint),
               stats.changed, stats.center_changed, stats.left, stats.top, stats.right, stats.bottom, stats.maximum);
        fflush(stdout);
        frame.Close();
        first = false;
        ++frame_count;
    }
    session.Close();
    pool.Close();
    if (clock_worker.joinable()) {
        clock_worker.request_stop();
        clock_worker.join();
    }
    if (clock_failed)
        throw std::runtime_error("owned clock sampling failed");
    for (const auto& state : clock_intervals)
        if (state.reads > 1 && state.first_ns < state.last_ns)
            printf("{\"native_clock\":{\"frame\":%d,\"tick\":%d,\"engine_time\":%.9g,"
                   "\"lower_ns\":%lld,\"upper_ns\":%lld,\"reads\":%u}}\n",
                   state.state.frame, state.state.tick, state.state.time,
                   state.first_ns, state.last_ns, state.reads);
    printf("{\"closed\":true,\"frames\":%d}\n", frame_count);
}
}

int wmain(int argc, wchar_t** argv) {
    if (argc != 3 && argc != 4)
        return 2;
    OwnedWindow window{static_cast<DWORD>(std::wcstoul(argv[1], nullptr, 10)), nullptr};
    const auto duration = std::wcstoul(argv[2], nullptr, 10);
    const auto address = argc == 4 ? std::wcstoull(argv[3], nullptr, 10) : 0;
    if (argc == 4 && (address < 0x10000 || address >= 0x7fffffffffff - 72))
        return 2;
    if (!window.pid || duration < 1000 || duration > 26000 || !EnumWindows(find_window, reinterpret_cast<LPARAM>(&window))
        || !window.window) {
        fputs("one owned visible CS2 window and a bounded duration required\n", stderr);
        return 2;
    }
    try {
        observe(window, duration, address);
        return 0;
    } catch (const winrt::hresult_error& error) {
        fwprintf(stderr, L"window capture failed %08X %ls\n", static_cast<uint32_t>(error.code().value), error.message().c_str());
    } catch (const std::exception& error) {
        fprintf(stderr, "window capture failed: %s\n", error.what());
    }
    return 1;
}
