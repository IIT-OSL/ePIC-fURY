// ePIC fURY golden test harness (Sprint 3, checklist row 6).
//
// Runs the deploy controller's OWN code path (unitree_rl_lab deploy headers, commit 4960b84):
//   isaaclab::ManagerBasedRLEnv built from params/deploy.yaml, its ObservationManager (term order, scales, clips,
//   projected gravity from the IMU quaternion, joint_pos_rel, last_action buffer, joystick -> velocity command
//   with range clamping), the OrtRunner on exported/policy.onnx, and the JointPositionAction (scale, offset, clip)
// on raw robot states recorded in Isaac Lab, without DDS or a robot. The only replaced piece is the source of the
// state: a fake Articulation whose data is filled from the CSV instead of from LowState, and a joystick whose sticks
// are set to the recorded command (ly = vx, lx = -vy, rx = -wz, the inverse of observations.h velocity_commands).
//
// Input CSV (no header), one row per policy step, Isaac Lab joint order:
//   gyro(3) quat_wxyz(4) q(12) dq(12) cmd(3)
// Output CSV (no header): obs(N) action(12) joint_target(12)
//
// Usage: go2_golden <policy_dir> <state.csv> <out.csv>
#include <fstream>
#include <iostream>
#include <sstream>

#include "isaaclab/envs/manager_based_rl_env.h"
#include "isaaclab/envs/mdp/observations/observations.h"
#include "isaaclab/envs/mdp/actions/joint_actions.h"
#include "isaaclab/algorithms/algorithms.h"

class FakeArticulation : public isaaclab::Articulation
{
public:
    void update() override {}  // data is set from the CSV
};

static void set_axis(unitree::common::Axis& a, float v)
{
    for (int i = 0; i < 5000; ++i) a(v);  // Axis low-pass filters (smooth = 0.03 per call); converge to v
}

int main(int argc, char** argv)
{
    if (argc != 4) {
        std::cerr << "usage: go2_golden <policy_dir> <state.csv> <out.csv>\n";
        return 2;
    }
    std::string policy_dir = argv[1];

    std::vector<std::vector<float>> rows;
    {
        std::ifstream f(argv[2]);
        std::string line;
        while (std::getline(f, line)) {
            std::vector<float> r;
            std::stringstream ss(line);
            std::string cell;
            while (std::getline(ss, cell, ',')) r.push_back(std::stof(cell));
            if (r.size() != 34) { std::cerr << "bad row with " << r.size() << " values\n"; return 1; }
            rows.push_back(r);
        }
    }

    auto robot = std::make_shared<FakeArticulation>();
    unitree::common::UnitreeJoystick joy;
    robot->data.joystick = &joy;

    isaaclab::ManagerBasedRLEnv env(YAML::LoadFile(policy_dir + "/params/deploy.yaml"), robot);
    env.alg = std::make_unique<isaaclab::OrtRunner>(policy_dir + "/exported/policy.onnx");

    auto load_state = [&](const std::vector<float>& r) {
        auto& d = robot->data;
        for (int i = 0; i < 3; ++i) d.root_ang_vel_b[i] = r[i];
        d.root_quat_w = Eigen::Quaternionf(r[3], r[4], r[5], r[6]);
        d.projected_gravity_b = d.root_quat_w.conjugate() * d.GRAVITY_VEC_W;  // as unitree_articulation.h
        for (int i = 0; i < 12; ++i) { d.joint_pos[i] = r[7 + i]; d.joint_vel[i] = r[19 + i]; }
        set_axis(joy.ly, r[31]);
        set_axis(joy.lx, -r[32]);
        set_axis(joy.rx, -r[33]);
    };

    load_state(rows[0]);
    env.reset();

    std::ofstream out(argv[3]);
    out.precision(9);
    for (auto& r : rows) {
        load_state(r);
        // == ManagerBasedRLEnv::step() without robot->update()
        env.episode_length += 1;
        auto obs = env.observation_manager->compute();
        auto act = env.alg->act(obs);
        env.action_manager->process_action(act);
        auto tgt = env.action_manager->processed_actions();
        const auto& o = obs.begin()->second;
        for (size_t i = 0; i < o.size(); ++i) out << (i ? "," : "") << o[i];
        for (float v : act) out << "," << v;
        for (float v : tgt) out << "," << v;
        out << "\n";
    }
    std::cout << "go2_golden: " << rows.size() << " steps, obs dim " << env.observation_manager->compute().begin()->second.size()
              << ", wrote " << argv[3] << "\n";
    return 0;
}
