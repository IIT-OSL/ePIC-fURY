// ePIC fURY copy of external/unitree_rl_lab/deploy/include/FSM/State_RLBase.h (unitree_rl_lab commit 4960b84).
// deploy/go2/include comes first in the include path (deploy/go2/CMakeLists.txt), so this file replaces the upstream
// header for every source that does #include "FSM/State_RLBase.h"; the upstream file itself is not edited.
//
// Only change: per-policy-step CSV logging (see epic_csv_logger.h), marked "ePIC fURY".
// The policy step itself is the same four calls as isaaclab::ManagerBasedRLEnv::step(), written out here so the
// observation vector and the raw action can be logged; gains, timing, observation and action handling are unchanged.
//
// Copyright (c) 2025, Unitree Robotics Co., Ltd.
// All rights reserved.

#pragma once

#include "FSM/FSMState.h"  // ePIC fURY: path from the include root (this copy is not next to FSMState.h)
#include "isaaclab/envs/mdp/actions/joint_actions.h"
#include "isaaclab/envs/mdp/terminations.h"
#include "epic_csv_logger.h"  // ePIC fURY

class State_RLBase : public FSMState
{
public:
    State_RLBase(int state_mode, std::string state_string);

    void enter()
    {
        // set gain
        for (int i = 0; i < env->robot->data.joint_stiffness.size(); ++i)
        {
            lowcmd->msg_.motor_cmd()[i].kp() = env->robot->data.joint_stiffness[i];
            lowcmd->msg_.motor_cmd()[i].kd() = env->robot->data.joint_damping[i];
            lowcmd->msg_.motor_cmd()[i].dq() = 0;
            lowcmd->msg_.motor_cmd()[i].tau() = 0;
        }

        env->robot->update();
        // Start policy thread
        policy_thread_running = true;
        policy_thread = std::thread([this]{
            using clock = std::chrono::high_resolution_clock;
            const std::chrono::duration<double> desiredDuration(env->step_dt);
            const auto dt = std::chrono::duration_cast<clock::duration>(desiredDuration);

            // Initialize timing
            auto sleepTill = clock::now() + dt;
            env->reset();

            // ePIC fURY: CSV logging
            const bool log_on = epic::CsvLogger::enabled();
            bool segment_started = false;
            const auto seg_start = clock::now();
            auto prev_start = seg_start;
            std::vector<float> tau(env->robot->data.joint_ids_map.size(), 0.0f);
            float rpy[3] = {0, 0, 0};

            while (policy_thread_running)
            {
                const auto step_start = clock::now();

                // == env->step() (isaaclab/envs/manager_based_rl_env.h), written out to keep obs and action
                env->episode_length += 1;
                env->robot->update();
                auto obs = env->observation_manager->compute();
                auto action = env->alg->act(obs);
                env->action_manager->process_action(action);

                // ePIC fURY: log this step
                if (log_on) {
                    if (!segment_started) {  // sizes known after the first step
                        csv.begin_segment(param::proj_dir / "logs", (int)obs.begin()->second.size(), (int)action.size());
                        segment_started = true;
                    }
                    {
                        std::lock_guard<std::mutex> lock(lowstate->mutex_);
                        for (size_t i = 0; i < tau.size(); ++i) {
                            tau[i] = lowstate->msg_.motor_state()[(int)env->robot->data.joint_ids_map[i]].tau_est();
                        }
                        for (int k = 0; k < 3; ++k) rpy[k] = lowstate->msg_.imu_state().rpy()[k];
                    }
                    const auto now = clock::now();
                    const double wall = std::chrono::duration<double>(
                        std::chrono::system_clock::now().time_since_epoch()).count();
                    csv.row(wall, env->episode_length,
                            std::chrono::duration<double>(step_start - seg_start).count(),
                            getStateString(), obs.begin()->second, action,
                            env->action_manager->processed_actions(),
                            env->robot->data.joint_pos, env->robot->data.joint_vel, tau, rpy,
                            std::chrono::duration<double, std::milli>(step_start - prev_start).count(),
                            std::chrono::duration<double, std::milli>(now - step_start).count());
                }
                prev_start = step_start;

                // Sleep
                std::this_thread::sleep_until(sleepTill);
                sleepTill += dt;
            }
            if (log_on) csv.flush();  // ePIC fURY
        });
    }

    void run();

    void exit()
    {
        policy_thread_running = false;
        if (policy_thread.joinable()) {
            policy_thread.join();
        }
    }

private:
    std::unique_ptr<isaaclab::ManagerBasedRLEnv> env;

    std::thread policy_thread;
    bool policy_thread_running = false;

    // ePIC fURY
    epic::CsvLogger csv;
};

REGISTER_FSM(State_RLBase)
