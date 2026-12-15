#pragma once

#include <stop_token>

#include <array>
#include <atomic>
#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

struct mjModel_;
struct mjData_;
struct mjvScene_;
struct mjrContext_;

namespace eos_mujoco {

struct Command {
  enum class Type {
    ArmMoveL,
    ArmMovePose,
    ArmMoveJ,
    ArmStop,
    BaseDrive,
    BaseNavigateRelative,
    BaseStop,
    GripperMove,
    GripperStop,
    Halt
  } type;
  std::array<double, 7> values{};  // XYZ+quaternion, six joints, or base x/y/yaw.
  bool relative_pose = false;
  bool close = false;
  double force_n = 0;
  // Continuous gripper target, in the same direction as the `opening` channel:
  // 0 = fully open, 100 = fully closed. Negative means unspecified, so the
  // binary `close` field drives GripperMove as before (backward compatible).
  double opening_percent = -1;
};
struct CommandResult {
  bool accepted = false;
  std::string error_code;
  // Simulation state at the outcome, captured before releasing the execution lock.
  double timestamp_ns = 0;
  std::uint64_t sequence = 0;
};
struct Snapshot {
  std::array<double, 6> joint_positions_rad{}, joint_velocities_rad_s{};
  std::array<double, 3> ee_position{}, ee_linear_velocity{};
  std::array<double, 4> ee_orientation_xyzw{0, 0, 0, 1};
  std::array<double, 3> base_pose{}, base_velocity{}, object_position{}, pinch_position{};
  std::array<std::array<double, 2>, 2> obstacle_positions{};
  bool arm_contact = false;
  std::string object_held_id;
  double gripper_force_n = 0, gripper_position_pct = 0;
  double simulation_time_s = 0;
  std::uint64_t sequence = 0;
};
// dev-only: live world pose of a free (graspable) body, read straight from
// mjData. This is simulator state for observation, NOT benchmark ground truth.
struct ObservedObject {
  std::string name;
  std::array<double, 3> position_m{};
};
struct CameraFrame {
  int width = 0, height = 0;
  std::int64_t timestamp_ns = 0;
  std::vector<std::uint8_t> jpeg;
  std::uint64_t sequence = 0;
};
struct StopProof {
  bool base_stopped = false, arm_stopped = false, gripper_stopped = false;
  std::uint64_t stop_epoch = 0;
  Snapshot snapshot;
};
struct Score {
  bool navigation = false, grasp = false, placement = false;
  int collisions = 0;
  double elapsed_s = 0;
};

struct CameraPose {
  std::array<double, 3> position{};
  double yaw_deg = 0, pitch_deg = 0;
};

struct RenderState;

class SimEngine {
 public:
  explicit SimEngine(std::string scene_path, int camera_width = 0, int camera_height = 0,
                     int jpeg_quality = 80);
  ~SimEngine();
  SimEngine(const SimEngine&) = delete;
  SimEngine& operator=(const SimEngine&) = delete;
  bool Load(std::string* error);
  bool Reset(std::uint64_t seed, std::string* error);
  static const std::array<const char*, 6>& ArmJointNames();
  CommandResult Execute(const Command& command,
                        std::optional<std::uint64_t> expected_stop_epoch = std::nullopt);
  StopProof ManagedStop(std::uint64_t reserved_epoch);
  StopProof ManagedStop() { return ManagedStop(ReserveManagedStopEpoch()); }
  std::uint64_t ReserveManagedStopEpoch();
  std::uint64_t StopEpoch() const;
  Snapshot GetSnapshot() const;
  std::vector<ObservedObject> ObservedObjects() const;  // dev-only, all free bodies.
  CameraFrame RenderCamera(std::optional<std::uint64_t> expected_stop_epoch = std::nullopt);
  CameraPose GetCameraPose() const;
  bool SetCameraPose(const CameraPose& pose);
  Score GetScore() const;
  void Step(int steps);
  void RunClock(std::stop_token shutdown, const std::atomic_bool& stop,
                const std::atomic_bool& paused, std::mutex& clock_mutex);
  bool MotionActive() const { return active_motion_.load(); }
  std::string SceneProfile() const;
  bool JointTargetsInRange(const std::array<double, 6>& targets) const;

 private:
  CommandResult ExecuteLocked(const Command& command,
                              std::optional<std::uint64_t> expected_stop_epoch,
                              std::unique_lock<std::mutex>& lock);
  enum class BenchmarkProfile { PickPlace, Navigation, CarNavigation };
  void StepLocked(int steps);
  Snapshot SnapshotLocked() const;
  bool ResolveIds(std::string* error);
  std::string scene_path_;
  int camera_width_ = 0, camera_height_ = 0;
  int jpeg_quality_ = 80;
  BenchmarkProfile profile_ = BenchmarkProfile::PickPlace;
  mutable std::mutex mutex_;
  mutable std::mutex render_mutex_;
  mjModel_* model_ = nullptr;
  mjData_* data_ = nullptr;
  RenderState* render_state_ = nullptr;
  bool render_failed_ = false;
  std::optional<CameraPose> camera_pose_;
  int joint_ids_[6]{}, actuator_ids_[6]{};
  int base_joint_ids_[3]{}, base_actuator_ids_[3]{};
  int gripper_actuator_id_ = -1, grip_site_id_ = -1, object_body_id_ = -1;
  int ee_site_id_ = -1, camera_id_ = -1, object_free_joint_id_ = -1;
  int left_pad_id_ = -1, right_pad_id_ = -1;
  int goal_site_id_ = -1;
  int wheel_joint_ids_[2]{}, wheel_actuator_ids_[2]{}, car_body_id_ = -1;
  std::vector<int> car_collision_geom_ids_;  // chassis/cabin only; wheels and casters roll legally.
  std::uint64_t sequence_ = 0, interruption_epoch_ = 0;
  std::atomic<std::uint64_t> stop_epoch_{0};
  std::atomic_bool active_motion_{false};
  double base_drive_[3]{}, base_hold_[3]{}, target_joint_[6]{}, gripper_target_ = 0;
  double base_drive_until_s_ = 0;  // 0 keeps legacy gRPC drive behavior.
  bool base_drive_active_ = false, halted_ = false, collision_active_ = false;
  int collisions_ = 0;
  double lifted_contact_duration_s_ = 0;
};
}  // namespace eos_mujoco
