/**
 * g++ -std=c++17 iio_client.cpp -o iio_client
 */
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/types.h>

#include <atomic>
#include <cassert>
#include <chrono>
#include <csignal>
#include <cstddef>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>

int registerSigintHandler();
template <typename Rep, typename Period>
std::string fmt_time(std::chrono::duration<Rep, Period> dt);
struct SecondsSinceBoot
{
  float operator()() const;
};
std::ostream& operator<<(std::ostream& os, const SecondsSinceBoot& val);
#define LOG std::cerr << SecondsSinceBoot{} << " "

// Write value to device path
void dev_write(const std::string& device_path, const std::string& value)
{
  std::ofstream ofs("/sys/bus/iio/devices/" + device_path);
  if (!ofs)
  {
    std::stringstream ss;
    ss << "Failed to write " << value << " to " << device_path << ": " << errno;
    throw std::runtime_error(ss.str());
  }
  ofs << value;
}

std::string dev_read(const std::string& device_path)
{
  std::ifstream ifs("/sys/bus/iio/devices/" + device_path);
  if (!ifs)
  {
    std::stringstream ss;
    ss << "Failed to read from " << device_path << ": " << errno;
    throw std::runtime_error(ss.str());
  }
  return std::string((std::istreambuf_iterator<char>(ifs)), std::istreambuf_iterator<char>());
}

// Enable IIO device scan elements and buffer
void enable(const std::string& device_path, const std::string& iio_name)
{
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_x_en", "1");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_y_en", "1");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_z_en", "1");
  dev_write(device_path + "/scan_elements/in_timestamp_en", "1");
  dev_write(device_path + "/buffer/enable", "1");

  LOG << "x_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_x_en");
  LOG << "y_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_y_en");
  LOG << "z_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_z_en");
  LOG << "timestamp_en: " << dev_read(device_path + "/scan_elements/in_timestamp_en");
  LOG << "buffer_en: " << dev_read(device_path + "/buffer/enable");
}

// Disable IIO device scan elements and buffer
void disable(const std::string& device_path, const std::string& iio_name)
{
#if 0
  // Note reverse order of enable
  dev_write(device_path + "/buffer/enable", "0");
  dev_write(device_path + "/scan_elements/in_timestamp_en", "0");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_z_en", "0");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_y_en", "0");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_x_en", "0");

  LOG << "buffer_en: " << dev_read(device_path + "/buffer/enable");
  LOG << "timestamp_en: " << dev_read(device_path + "/scan_elements/in_timestamp_en");
  LOG << "z_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_z_en");
  LOG << "y_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_y_en");
  LOG << "x_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_x_en");
#else
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_x_en", "0");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_y_en", "0");
  dev_write(device_path + "/scan_elements/in_" + iio_name + "_z_en", "0");
  dev_write(device_path + "/scan_elements/in_timestamp_en", "0");
  dev_write(device_path + "/buffer/enable", "0");

  LOG << "x_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_x_en");
  LOG << "y_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_y_en");
  LOG << "z_en: " << dev_read(device_path + "/scan_elements/in_" + iio_name + "_z_en");
  LOG << "timestamp_en: " << dev_read(device_path + "/scan_elements/in_timestamp_en");
  LOG << "buffer_en: " << dev_read(device_path + "/buffer/enable");
#endif
}

std::atomic<bool> sigint{false};
std::string device_path, iio_name;

int main(int argc, char** argv)
try
{
  if (argc < 2)
  {
    std::cerr << "Usage:\n";
    std::cerr << argv[0] << " <sensor{acc|gyr}> [capture_duration_seconds]";
    return -1;
  }

  if (registerSigintHandler() != 0)
  {
    std::cerr << "Failed register signal handler\n";
    return -1;
  }

  std::chrono::system_clock::duration capture_duration{0};

  if (argc >= 3)
  {
    capture_duration = std::chrono::seconds(std::stoi(argv[2]));
  }

  const auto stats_every = std::chrono::seconds(2);

  // https://github.com/torvalds/linux/blob/master/tools/iio/iio_generic_buffer.c#L54
  const size_t scan_size = 16;
  float scale, frequency;

  if (std::string(argv[1]).compare("acc") == 0)
  {
    device_path = "iio:device0";
    iio_name = "accel";
    scale = 0.003591f;
    frequency = 100.0f;
  }
  else if (std::string(argv[1]).compare("gyr") == 0)
  {
    device_path = "iio:device1";
    iio_name = "anglvel";
    scale = 0.000266;
    frequency = 100.0f;
  }
  else
  {
    std::cerr << "Unknown sensor " << argv[1] << "\n";
    return -1;
  }

  // Configure sampling frequency and scale
  dev_write(device_path + "/in_" + iio_name + "_sampling_frequency", std::to_string(frequency));
  dev_write(device_path + "/in_" + iio_name + "_scale", std::to_string(scale));

  // Enable scan elements and buffer
  enable(device_path, iio_name);

  // Open IIO device file for capture
  const std::string iio_dev_path = "/dev/" + device_path;
  int fd = open(iio_dev_path.c_str(), O_RDONLY | O_NONBLOCK);
  if (fd < 0)
  {
    std::stringstream ss;
    ss << "Failed to open device " << device_path << ": " << fd << "\n";
    throw std::runtime_error(ss.str());
  }

  LOG << "Starting capture on " << device_path << " (" << iio_name << ") for "
      << std::chrono::duration_cast<std::chrono::seconds>(capture_duration).count()
      << " seconds (CTRL+C to stop)\n";

  uint64_t sample_count{0};
  uint64_t hw_t_ns_prev{0};
  uint64_t hw_t_ns{0};
  float hw_dt_ms{0.0f};
  float hw_freq{0.0f};
  std::unique_ptr<uint8_t[]> buff(new uint8_t[scan_size]);

  const auto t_begin = std::chrono::system_clock::now();
  auto t_stats = t_begin;
  while (sigint.load() == false)
  {
    const auto t_now = std::chrono::system_clock::now();
    const auto dt = t_now - t_begin;

    if (capture_duration > std::chrono::seconds{0} && dt >= capture_duration)
    {
      LOG << std::chrono::duration_cast<std::chrono::seconds>(capture_duration).count()
          << " seconds elapsed. \n";
      break;
    }

    fd_set fds;
    FD_ZERO(&fds);
    FD_SET(fd, &fds);
    struct timeval tv = {1, 0};

    int ret = select(fd + 1, &fds, nullptr, nullptr, &tv);
    if (ret < 0) // error
    {
      LOG << "Could not select on IIO device buffer: " << ret << "\n";
      break;
    }

    if (ret == 0) // timeout
    {
      LOG << "Timed out during select on IIO device buffer.\n";
      continue;
    }

    assert(ret == 1);

    int len = read(fd, buff.get(), scan_size);
    if (len < 0 || static_cast<size_t>(len) != scan_size)
    {
      LOG << "Read failed from IIO device " << device_path << ": " << len;
      break;
    }

    std::memcpy(&hw_t_ns, buff.get() + 8, sizeof(uint64_t));

    hw_dt_ms = ((hw_t_ns - hw_t_ns_prev) * 1.0e-6);
    hw_freq = 1000.0 / hw_dt_ms;
    hw_t_ns_prev = hw_t_ns;
    ++sample_count;

    if ((t_now - t_stats) > stats_every)
    {
      LOG << "Stats:\n" //
          << "  time: " << fmt_time(t_now.time_since_epoch()) << "\n"
          << "  elapsed: " << fmt_time(dt) << "\n"
          << "  samples: " << sample_count << "\n"
          << "  last hw timestamp [ns]: " << hw_t_ns << "\n"
          << "  last hw delta [ms]: " << hw_dt_ms << "(" << hw_freq << " Hz)\n"
          << "\n"; //
      t_stats = t_now;
    }
  }

  // Close IIO device file
  close(fd);

  LOG << "Stopping capture\n";

  // Disable scan elements and buffer
  disable(device_path, iio_name);

  return 0;
}
catch (const std::exception& e)
{
  LOG << e.what();
  disable(device_path, iio_name);
}
catch (...)
{
  LOG << "Unknown error";
  disable(device_path, iio_name);
}

void sigintHandlerFn(int, siginfo_t*, void*)
{
  sigint.store(true);
}

int registerSigintHandler()
{
  struct sigaction sa;
  memset(&sa, 0, sizeof(sa));
  sa.sa_sigaction = &sigintHandlerFn;
  sa.sa_flags = SA_SIGINFO;
  if (sigaction(SIGINT, &sa, nullptr) != 0)
  {
    return -1;
  }

  return 0;
}

template <typename Rep, typename Period>
std::string fmt_time(std::chrono::duration<Rep, Period> dt)
{
  if (dt < std::chrono::milliseconds(0))
  {
    return "N/A";
  }
  const std::chrono::hours hh = std::chrono::duration_cast<std::chrono::hours>(dt) % 24;
  const std::chrono::minutes mm = std::chrono::duration_cast<std::chrono::minutes>(dt) % 60;
  const std::chrono::seconds ss = std::chrono::duration_cast<std::chrono::seconds>(dt) % 60;
  std::stringstream s;
  s << std::setfill('0') << std::setw(2) //
    << hh.count() << ':'                 //
    << std::setfill('0') << std::setw(2) //
    << mm.count() << ':'                 //
    << std::setfill('0') << std::setw(2) //
    << ss.count();
  return s.str();
}

float SecondsSinceBoot::operator()() const
{
  timespec ts;
  clock_gettime(CLOCK_BOOTTIME, &ts);
  return float((double(ts.tv_sec) * 1e9 + double(ts.tv_nsec)) * 1e-9);
}

std::ostream& operator<<(std::ostream& os, const SecondsSinceBoot& val)
{
  return os << "[" << val() << "]";
}