#include <boost/filesystem.hpp>

#include <fcntl.h>
#include <sys/stat.h>
#include <sys/types.h>

#include "utils.hpp"

#include <csignal>
#include <fstream>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <thread>

int open();
int close();
int start();
int stop();

struct IIOChannel
{
  std::string name;
  std::string type;
  size_t bytes;
  size_t location;
};

struct IIODevice
{
  std::string devicePath;
  std::string iioName;
  std::vector<IIOChannel> channels;
  size_t scanSize;
  std::thread captureThread;
  std::atomic<bool> running{false};
  std::atomic<int> unrecoverable_error{0};
  SensorStats stats;
};

std::unique_ptr<IIODevice> accDevice, gyrDevice;

int dev_write(const std::string& device, const std::string& path, const std::string& value)
{
  std::ofstream ofs((boost::filesystem::path(device) / path).string());
  if (!ofs)
  {
    std::cerr << "Failed to write " << value << " to " << device << "/" << path << "\n";
    return errno;
  }
  ofs << value;
  return 0;
}

#define CHECK_RET_VALUE(RET) \
  if (RET != 0)              \
  {                          \
    return RET;              \
  }

int dev_enable(const std::string& device, const std::string& iio_name, bool enable)
{
  const std::string value = enable ? "1" : "0";
  CHECK_RET_VALUE(dev_write(device, "scan_elements/in_" + iio_name + "_x_en", value));
  CHECK_RET_VALUE(dev_write(device, "scan_elements/in_" + iio_name + "_y_en", value));
  CHECK_RET_VALUE(dev_write(device, "scan_elements/in_" + iio_name + "_z_en", value));
  CHECK_RET_VALUE(dev_write(device, "scan_elements/in_timestamp_en", value));
  CHECK_RET_VALUE(dev_write(device, "buffer/enable", value));

  return 0;
}

int open()
{
  auto openDevice = [](const char* device_path, const char* iio_name)
  {
    std::unique_ptr<IIODevice> dev(new IIODevice());
    dev->devicePath = device_path;
    dev->iioName = iio_name;
    dev->channels = {
      IIOChannel{
        .name = dev->devicePath + "_x",
        .type = "le:s16/16>>0",
        .bytes = 16 / 8,
        .location = 0,
      },
      IIOChannel{
        .name = dev->devicePath + "_y",
        .type = "le:s16/16>>0",
        .bytes = 16 / 8,
        .location = 0,
      },
      IIOChannel{
        .name = dev->devicePath + "_z",
        .type = "le:s16/16>>0",
        .bytes = 16 / 8,
        .location = 0,
      },
      IIOChannel{
        .name = "timestamp",
        .type = "le:u64/64>>0",
        .bytes = 64 / 8,
        .location = 0,
      },
    };

    // https://github.com/torvalds/linux/blob/master/tools/iio/iio_generic_buffer.c#L54
    {
      dev->scanSize = 0;
      size_t max = 0;
      size_t misalignment;

      for (auto& channel : dev->channels)
      {
        assert(channel.bytes > 0);
        if (channel.bytes > max)
        {
          max = channel.bytes;
        }
        if (dev->scanSize % channel.bytes == 0)
        {
          channel.location = dev->scanSize;
        }
        else
        {
          channel.location = dev->scanSize - dev->scanSize % channel.bytes + channel.bytes;
        }

        dev->scanSize = channel.location + channel.bytes;
      }

      /*
       * We want the data in next sample to also be properly aligned so
       * we'll add padding at the end if needed. Adding padding only
       * works for channel data which size is 2^n bytes.
       */
      assert(max > 0);
      misalignment = dev->scanSize % max;
      if (misalignment)
      {
        dev->scanSize += max - misalignment;
      }
    }

    for (auto& channel : dev->channels)
    {
      std::cerr << channel.name << "\n";
      std::cerr << "  " << channel.type << "\n";
      std::cerr << "  " << channel.bytes << "\n";
      std::cerr << "  " << channel.location << "\n";
    }
    std::cerr << "  " << dev->scanSize << "\n";

    return dev;
  };

  accDevice = openDevice("/sys/bus/iio/devices/iio:device0", "accel");
  if (accDevice == nullptr)
  {
    std::cerr << "Failed to open accelerometer\n";
    return -1;
  }

  gyrDevice = openDevice("/sys/bus/iio/devices/iio:device1", "anglvel");
  if (gyrDevice == nullptr)
  {
    std::cerr << "Failed to open gyroscope\n";
    return -1;
  }

  CHECK_RET_VALUE(dev_write(accDevice->devicePath,
                            "in_" + accDevice->iioName + "_sampling_frequency",
                            std::to_string(100.0f)));
  CHECK_RET_VALUE(
    dev_write(accDevice->devicePath, "in_" + accDevice->iioName + "_scale", std::to_string(0.003591)));

  CHECK_RET_VALUE(dev_write(gyrDevice->devicePath,
                            "in_" + gyrDevice->iioName + "_sampling_frequency",
                            std::to_string(100.0f)));
  CHECK_RET_VALUE(
    dev_write(gyrDevice->devicePath, "in_" + gyrDevice->iioName + "_scale", std::to_string(0.000266)));

  return 0;
}

int close()
{
  accDevice.reset(nullptr);
  gyrDevice.reset(nullptr);

  return 0;
}

int start()
{
  auto startDevice = [](IIODevice& dev) -> int
  {
    CHECK_RET_VALUE(dev_enable(dev.devicePath, dev.iioName, true));

    int fd =
      open((boost::filesystem::path("/dev") / boost::filesystem::path(dev.devicePath).filename())
             .string()
             .c_str(),
           O_RDONLY | O_NONBLOCK);
    if (fd < 0)
    {
      dev_enable(dev.devicePath, dev.iioName, false);
      std::cerr << "Failed to open device " << dev.devicePath;
      return fd;
    }

    dev.running = true;
    dev.captureThread = std::thread(
      [&, fd]()
      {
        static const int k_max_retries{15}; ///< x1s `select` timeout -> 15 up to seconds retry
        int retry{0};
        std::chrono::nanoseconds prevTimestamp{0};

        while (dev.running)
        {
          fd_set fds;
          FD_ZERO(&fds);
          FD_SET(fd, &fds);
          struct timeval tv = {1, 0};
          int ret = select(fd + 1, &fds, nullptr, nullptr, &tv);
          if (ret < 0)
          {
            std::cerr << "Could not select on IIO device buffer\n";
            dev.unrecoverable_error.store(-1);
            break;
          }

          if (ret == 0)
          {
            if (retry >= k_max_retries)
            {
              std::cerr << "Timed out during select on IIO device buffer. Max retried reached.\n";
              dev.unrecoverable_error.store(-1);
              break;
            }
            ++retry;
            std::cerr << "Timed out during select on IIO device buffer. Trying again.\n";
            continue;
          }

          assert(ret == 1);
          std::vector<uint8_t> raw(dev.scanSize);
          int len = read(fd, raw.data(), raw.size());
          if (len < 0 || static_cast<size_t>(len) != raw.size())
          {
            std::cerr << "Read failed from IIO device buffer\n";
            dev.unrecoverable_error.store(-1);
            break;
          }

          assert(dev.channels.size() == 4);
          int16_t s16x, s16y, s16z;
          std::memcpy(&s16x, raw.data() + dev.channels[0].location, sizeof(int16_t));
          std::memcpy(&s16y, raw.data() + dev.channels[1].location, sizeof(int16_t));
          std::memcpy(&s16z, raw.data() + dev.channels[2].location, sizeof(int16_t));

          uint64_t t_ns{0};
          std::memcpy(&t_ns, raw.data() + dev.channels[3].location * sizeof(uint8_t), sizeof(t_ns));
          auto timestamp = std::chrono::nanoseconds(t_ns);

          retry = 0; ///< Reset retry counter after successful read

          if (timestamp == prevTimestamp)
          {
            std::cerr << "Duplicate IMU sample timestamp detected. Discarding.\n";
            continue;
          }
          if (timestamp < prevTimestamp)
          {
            std::cerr << "Non-monotonic IMU sample timestamp detected. Discarding.";
            continue;
          }

          dev.stats.ping(std::chrono::nanoseconds(timestamp));

          prevTimestamp = timestamp;
        }

        close(fd);
      });

    return 0;
  };

  CHECK_RET_VALUE(startDevice(*accDevice));
  CHECK_RET_VALUE(startDevice(*gyrDevice));

  return 0;
}

int stop()
{
  auto stopDevice = [](IIODevice& dev) -> int
  {
    dev.running.store(false);
    if (dev.captureThread.joinable())
    {
      dev.captureThread.join();
    }
    CHECK_RET_VALUE(dev_enable(dev.devicePath, dev.iioName, false));

    return 0;
  };

  CHECK_RET_VALUE(stopDevice(*accDevice));
  CHECK_RET_VALUE(stopDevice(*gyrDevice));

  return 0;
}

std::atomic<bool> sigint{false};
int registerSigintHandler();

int main(int argc, char** argv)
{
  if (registerSigintHandler() != 0)
  {
    std::cerr << "Failed register SIGINT handler\n";
    return -1;
  }

  if (open() != 0)
  {
    std::cerr << "Failed to open IMU\n";
    return -1;
  }

  const auto tBegin = SensorStats::Clock::now();
  auto dT = tBegin - tBegin;
  if (start() != 0)
  {
    std::cerr << "Failed to start IMU\n";
    return -1;
  }

  int run_for_s = -1;
  if (argc > 1)
  {
    run_for_s = std::stoi(argv[1]);
  }

  std::cout << ">>> IMU runner started, press Ctrl-C to stop" << std::endl;
  if (run_for_s > 0)
  {
    std::cout << ">>> (Will stop after " << run_for_s << " seconds )" << std::endl;
  }

  auto time_since_boot_s = []()
  {
    timespec ts;
    clock_gettime(CLOCK_BOOTTIME, &ts);
    return float((double(ts.tv_sec) * 1e9 + double(ts.tv_nsec)) * 1e-9);
  };

  auto fmt_time = [&](const auto& dT) -> std::string
  {
    if (dT < std::chrono::milliseconds(0))
    {
      return "N/A";
    }
    float seconds = time_since_boot_s();

    const std::chrono::hours hh = std::chrono::duration_cast<std::chrono::hours>(dT) % 24;
    const std::chrono::minutes mm = std::chrono::duration_cast<std::chrono::minutes>(dT) % 60;
    const std::chrono::seconds ss = std::chrono::duration_cast<std::chrono::seconds>(dT) % 60;
    std::stringstream stream;
    stream << "[" << seconds << "] " << std::setfill('0') << std::setw(2) << hh.count() << ':'
           << std::setfill('0') << std::setw(2) << mm.count() << ':' << std::setfill('0')
           << std::setw(2) << ss.count();
    return stream.str();
  };

  while (sigint.load() == false)
  {
    if (accDevice->unrecoverable_error.load() != 0)
    {
      std::cout << ">>> Unrecoverable accelerometer error!" << std::endl;
      break;
    }
    if (gyrDevice->unrecoverable_error.load() != 0)
    {
      std::cout << ">>> Unrecoverable gyroscope error!" << std::endl;
      break;
    }

    const auto tNow = SensorStats::Clock::now();
    dT = tNow - tBegin;

    if (run_for_s > 0 && dT >= std::chrono::seconds(run_for_s))
    {
      std::cout << ">>> " << run_for_s << " seconds elapsed. Stopping..." << std::endl;
      break;
    }

    std::cout << "Uptime: " << fmt_time(dT) << "\n";
    auto logStats = [&](IIODevice& dev)
    {
      const auto& s = dev.stats;
      std::cout << dev.iioName << ": " << s.numSamples << " ("
                << fmt_time(s.timestamp.load() - tBegin) << ") - " << std::fixed
                << std::setprecision(1) << s.fps << "fps\n";
    };
    logStats(*accDevice);
    logStats(*gyrDevice);
    std::cout << std::flush;
    std::this_thread::sleep_for(std::chrono::seconds(1U));
  }
  std::cout << std::endl;

  if (stop() != 0)
  {
    std::cerr << "Failed to stop IMU\n";
    return -1;
  }

  std::cout << ">>>  IMU runner stopped" << std::endl;

  const int ec_accDevice = accDevice->unrecoverable_error.load();
  const int ec_gyrDevice = gyrDevice->unrecoverable_error.load();

  if (close() != 0)
  {
    std::cerr << "Failed to close IMU\n";
    return -1;
  }

  if (ec_accDevice != 0)
  {
    return ec_accDevice;
  }
  return ec_gyrDevice;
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
