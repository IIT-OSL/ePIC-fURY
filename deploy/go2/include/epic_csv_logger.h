// ePIC fURY: per-policy-step CSV logger for the Go2 deploy controller (Sprint 3, /s3-logging).
//
// One file per controller process ("session"), created the first time the Velocity (policy) state is entered:
//   <proj_dir>/logs/go2_ctrl_YYYYMMDD-HHMMSS.csv     (proj_dir = folder above build/ or bin/, see param.h)
// Every later entry into the policy state in the same process appends to the same file with segment += 1.
// Set EPIC_NO_CSV=1 in the environment to switch logging off.
//
// Columns (joint arrays are in ISAAC LAB joint order, the policy's order, i.e. index i = joint_ids_map[i] in the SDK):
//   wall_time      unix time, s
//   segment        how many times the policy state was entered in this process (1, 2, ...)
//   step           policy step since the segment started (1 = first policy step)
//   t              s since the segment started
//   state          controller state name (always the policy state here)
//   cmd_vx cmd_vy cmd_wz      velocity command fed to the policy (after clamping to deploy.yaml ranges)
//   obs_0..obs_N-1            full policy input vector, exactly as given to the ONNX model
//   act_0..act_11             raw policy output
//   qtgt_0..qtgt_11           joint position targets sent to the motors (act * scale + default, clipped), rad
//   q_0..q_11 dq_0..dq_11     measured joint position (rad) / velocity (rad/s)
//   tau_0..tau_11             estimated joint torque from the motor driver (tau_est), Nm
//   roll pitch yaw            IMU rpy, rad
//   period_ms                 time since the previous policy step started (target: step_dt = 20 ms)
//   compute_ms                time spent in this policy step (state read + observation + inference + action)
//   log_ms                    time the policy thread spent formatting/queueing the PREVIOUS row (logging overhead)
//
// Disk I/O never happens in the policy thread: rows are formatted into a string there (a few microseconds) and handed
// to a writer thread that writes them out every 200 ms (and fflush()es). A crash or power cut loses at most ~0.2 s.
#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include <spdlog/spdlog.h>

namespace epic
{

class CsvLogger
{
public:
    static bool enabled()
    {
        const char* v = std::getenv("EPIC_NO_CSV");
        return !(v && std::string(v) == "1");
    }

    // Opens the file and starts the writer thread on first use; later calls start a new segment in the same file.
    void begin_segment(const std::filesystem::path& dir, int n_obs, int n_act)
    {
        if (!fp_) {
            std::filesystem::create_directories(dir);
            std::time_t now = std::time(nullptr);
            char stamp[32];
            std::strftime(stamp, sizeof(stamp), "%Y%m%d-%H%M%S", std::localtime(&now));
            path_ = dir / (std::string("go2_ctrl_") + stamp + ".csv");
            fp_ = std::fopen(path_.c_str(), "w");
            if (!fp_) {
                spdlog::error("CSV log: cannot open {}", path_.string());
                return;
            }
            n_obs_ = n_obs;
            n_act_ = n_act;
            pending_ = header();
            running_ = true;
            writer_ = std::thread([this] { writer_loop(); });
            spdlog::info("CSV log: {}", path_.string());
        }
        segment_ += 1;
    }

    template <typename VecObs, typename VecAct, typename VecQ>
    void row(double wall_time, long step, double t, const std::string& state,
             const VecObs& obs, const VecAct& act, const VecAct& qtgt,
             const VecQ& q, const VecQ& dq, const std::vector<float>& tau,
             const float rpy[3], double period_ms, double compute_ms)
    {
        if (!fp_) return;
        const auto t0 = std::chrono::steady_clock::now();
        std::string& s = scratch_;
        s.clear();
        char b[64];
        // command = obs terms 6..8 for this task (base_ang_vel 3, projected_gravity 3, velocity_commands 3, ...)
        std::snprintf(b, sizeof(b), "%.6f,%d,%ld,%.4f,", wall_time, segment_, step, t);
        s += b;
        s += state;
        for (int i = 6; i < 9; ++i) add(s, at(obs, i), "%.5g");
        for (int i = 0; i < n_obs_; ++i) add(s, at(obs, i), "%.6g");
        for (int i = 0; i < n_act_; ++i) add(s, at(act, i), "%.6g");
        for (int i = 0; i < n_act_; ++i) add(s, at(qtgt, i), "%.6g");
        for (int i = 0; i < n_act_; ++i) add(s, (double)q[i], "%.6g");
        for (int i = 0; i < n_act_; ++i) add(s, (double)dq[i], "%.6g");
        for (int i = 0; i < n_act_; ++i) add(s, at(tau, i), "%.6g");
        for (int k = 0; k < 3; ++k) add(s, rpy[k], "%.5g");
        add(s, period_ms, "%.4f");
        add(s, compute_ms, "%.4f");
        add(s, last_log_ms_, "%.4f");
        s += '\n';
        {
            std::lock_guard<std::mutex> lk(mtx_);
            pending_ += s;
        }
        last_log_ms_ = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    }

    void flush()  // called when the policy state exits: write everything now
    {
        if (fp_) write_pending();
    }

    ~CsvLogger()
    {
        if (writer_.joinable()) {
            running_ = false;
            cv_.notify_all();
            writer_.join();
        }
        if (fp_) {
            write_pending();
            std::fclose(fp_);
        }
    }

private:
    template <typename V>
    static double at(const V& v, int i) { return i < (int)v.size() ? (double)v[i] : 0.0; }

    static void add(std::string& s, double v, const char* fmt)
    {
        char b[32];
        b[0] = ',';
        std::snprintf(b + 1, sizeof(b) - 1, fmt, v);
        s += b;
    }

    std::string header() const
    {
        std::string h = "wall_time,segment,step,t,state,cmd_vx,cmd_vy,cmd_wz";
        for (int i = 0; i < n_obs_; ++i) h += ",obs_" + std::to_string(i);
        const char* groups[] = {"act", "qtgt", "q", "dq", "tau"};
        for (auto g : groups)
            for (int i = 0; i < n_act_; ++i) h += std::string(",") + g + "_" + std::to_string(i);
        h += ",roll,pitch,yaw,period_ms,compute_ms,log_ms\n";
        return h;
    }

    void write_pending()
    {
        std::string out;
        {
            std::lock_guard<std::mutex> lk(mtx_);
            out.swap(pending_);
        }
        std::lock_guard<std::mutex> lk(io_mtx_);
        if (!out.empty()) std::fwrite(out.data(), 1, out.size(), fp_);
        std::fflush(fp_);
    }

    void writer_loop()
    {
        std::unique_lock<std::mutex> lk(cv_mtx_);
        while (running_) {
            cv_.wait_for(lk, std::chrono::milliseconds(200));
            write_pending();
        }
    }

    std::FILE* fp_ = nullptr;
    std::filesystem::path path_;
    int n_obs_ = 0, n_act_ = 0, segment_ = 0;
    std::string scratch_, pending_;
    double last_log_ms_ = 0.0;
    std::mutex mtx_, io_mtx_, cv_mtx_;
    std::condition_variable cv_;
    std::atomic<bool> running_{false};
    std::thread writer_;
};

} // namespace epic
