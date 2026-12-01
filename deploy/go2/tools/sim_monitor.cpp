// ePIC fURY sim-to-sim monitor (Sprint 3, checklist row 7). SIMULATION ONLY: listens, never publishes.
//
// Subscribes to what unitree_mujoco publishes on the loopback interface and writes a CSV at 100 Hz:
//   rt/lowstate        IMU quaternion (w,x,y,z), gyro, joint q (SDK motor order 0-11)
//   rt/sportmodestate  ground-truth position / world-frame velocity of the IMU site (unitree_mujoco fills these
//                      from its frame_pos / frame_vel sensors; the deploy controller does not use them)
// Used to compute velocity-tracking numbers and to re-render the run with a chase camera (tools/sim2sim_render.py).
//
// Usage: go2_sim_monitor <network, e.g. lo> <out.csv> [seconds, default 600]
#include <chrono>
#include <csignal>
#include <cstdio>
#include <thread>

#include "unitree/dds_wrapper/robots/go2/go2.h"

static volatile bool g_run = true;

int main(int argc, char** argv)
{
    if (argc < 3) {
        std::fprintf(stderr, "usage: go2_sim_monitor <network> <out.csv> [seconds]\n");
        return 2;
    }
    std::string net = argv[1];
    if (net != "lo") {  // hard project rule: never talk to the real robot
        std::fprintf(stderr, "go2_sim_monitor: refusing interface '%s' (simulation on lo only)\n", net.c_str());
        return 2;
    }
    double seconds = argc > 3 ? std::atof(argv[3]) : 600.0;
    std::signal(SIGINT, [](int) { g_run = false; });
    std::signal(SIGTERM, [](int) { g_run = false; });

    unitree::robot::ChannelFactory::Instance()->Init(0, net);
    unitree::robot::go2::subscription::LowState low;
    unitree::robot::go2::subscription::SportModeState high;
    low.wait_for_connection();

    std::FILE* f = std::fopen(argv[2], "w");
    if (!f) { std::perror("fopen"); return 1; }
    std::fprintf(f, "wall_time,px,py,pz,vx_w,vy_w,vz_w,qw,qx,qy,qz,gx,gy,gz");
    for (int i = 0; i < 12; ++i) std::fprintf(f, ",q_sdk_%d", i);
    std::fprintf(f, "\n");

    using clock = std::chrono::steady_clock;
    auto t_end = clock::now() + std::chrono::duration_cast<clock::duration>(std::chrono::duration<double>(seconds));
    auto next = clock::now();
    long n = 0;
    while (g_run && clock::now() < t_end) {
        double wall = std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
        float p[3], v[3], qt[4], gy[3], q[12];
        {
            std::lock_guard<std::mutex> lk(high.mutex_);
            for (int i = 0; i < 3; ++i) { p[i] = high.msg_.position()[i]; v[i] = high.msg_.velocity()[i]; }
        }
        {
            std::lock_guard<std::mutex> lk(low.mutex_);
            for (int i = 0; i < 4; ++i) qt[i] = low.msg_.imu_state().quaternion()[i];
            for (int i = 0; i < 3; ++i) gy[i] = low.msg_.imu_state().gyroscope()[i];
            for (int i = 0; i < 12; ++i) q[i] = low.msg_.motor_state()[i].q();
        }
        std::fprintf(f, "%.6f,%.5f,%.5f,%.5f,%.5f,%.5f,%.5f,%.6f,%.6f,%.6f,%.6f,%.5f,%.5f,%.5f",
                     wall, p[0], p[1], p[2], v[0], v[1], v[2], qt[0], qt[1], qt[2], qt[3], gy[0], gy[1], gy[2]);
        for (int i = 0; i < 12; ++i) std::fprintf(f, ",%.5f", q[i]);
        std::fprintf(f, "\n");
        if (++n % 100 == 0) std::fflush(f);
        next += std::chrono::milliseconds(10);
        std::this_thread::sleep_until(next);
    }
    std::fclose(f);
    std::printf("go2_sim_monitor: %ld rows -> %s\n", n, argv[2]);
    return 0;
}
