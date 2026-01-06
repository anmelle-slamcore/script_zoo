#include <Argus/Argus.h>
#include <EGLStream/EGLStream.h>
#include <EGLStream/NV/ImageNativeBuffer.h>

#include "utils.hpp"

#include <csignal>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <thread>

#define CHECK_STATUS_OR_NULL(OBJ, MSG)          \
  if (Argus::STATUS_OK != status || !OBJ)       \
  {                                             \
    std::cerr << MSG << ": " << status << "\n"; \
    return -1;                                  \
  }

#define CHECK_NULL(OBJ, MSG)  \
  if (!OBJ)                   \
  {                           \
    std::cerr << MSG << "\n"; \
    return -1;                \
  }

#define CHECK_STATUS(MSG)                       \
  if (Argus::STATUS_OK != status)               \
  {                                             \
    std::cerr << MSG << ": " << status << "\n"; \
    return -1;                                  \
  }

#define CHECK_STATUS_NO_EXIT(MSG)               \
  if (Argus::STATUS_OK != status)               \
  {                                             \
    std::cerr << MSG << ": " << status << "\n"; \
  }

float time_since_boot_s()
{
  timespec ts;
  clock_gettime(CLOCK_BOOTTIME, &ts);
  return float((double(ts.tv_sec) * 1e9 + double(ts.tv_nsec)) * 1e-9);
}

/**
 * Our camera management interfaces follow this lifecycle model
 *
 *           +------------> open()
 *           |                |
 *           |                v
 *           |   +--------> start()
 *           |   |            |
 *           |   |    capture thread loop
 *           |   |            |
 *           |   |            v
 *           |   +--------- stop()
 *           |                |
 *           |                v
 *           +------------- close()
 */
int open();
int close();
int start();
int stop();

/**
 * Camera context data, global in this sample for simplicity
 */
Argus::UniqueObj<Argus::CameraProvider> provider;
Argus::UniqueObj<Argus::CaptureSession> captureSession;
Argus::UniqueObj<Argus::OutputStreamSettings> outputStreamSettings;
Argus::UniqueObj<Argus::Request> request;
std::vector<Argus::UniqueObj<Argus::OutputStream>> streams;
Argus::ICaptureSession* iCaptureSession;

Argus::IEventProvider* eventProvider{nullptr};
Argus::UniqueObj<Argus::EventQueue> queue;
Argus::IEventQueue* iQueue{nullptr};

std::vector<Argus::UniqueObj<EGLStream::FrameConsumer>> consumers;
struct ConsumerData
{
  EGLStream::IFrameConsumer* iConsumer{nullptr};
  int fd{-1};
  NvBufSurface* nvBufSurface{nullptr};
};
std::vector<ConsumerData> consumerData;

struct SensorData
{
  std::unique_ptr<uint8_t[]> data;
  uint32_t width{0};
  uint32_t height{0};
  uint64_t timestamp{0};
  std::unique_ptr<SensorStats> stats;
};
std::vector<SensorData> sensorData;

std::thread captureThread;
std::atomic<bool> running{false};
std::atomic<bool> draining{false};
std::atomic<int> unrecoverable_error{0};

int open()
{
  std::cerr << "<<< open() BEGIN\n";

  Argus::Status status{Argus::STATUS_OK};

  // Create provider
  provider = Argus::UniqueObj<Argus::CameraProvider>(Argus::CameraProvider::create(&status));
  CHECK_STATUS_OR_NULL(provider, "Failed to create camera provider");
  Argus::ICameraProvider* iProvider = Argus::interface_cast<Argus::ICameraProvider>(provider);
  CHECK_NULL(iProvider, "Failed to get camera provider interface");

  // Here we assume we have one Hawk stereo module connected, in production we
  // check the module IDs
  std::vector<Argus::CameraDevice*> devices;
  status = iProvider->getCameraDevices(&devices);
  CHECK_STATUS("Failed to get camera devices");
  if (devices.size() != 2)
  {
    std::cerr << "No Hawk module found: " << status << "\n";
    return -1;
  }

  // For simplicity, choose first mode. In production we search for a
  // 1920x1200@15fps.
  Argus::ICameraProperties* iCameraProperties =
    Argus::interface_cast<Argus::ICameraProperties>(devices.front());
  CHECK_NULL(iCameraProperties, "Failed to get camera properties interface");
  std::vector<Argus::SensorMode*> modes;
  status = iCameraProperties->getBasicSensorModes(&modes);
  CHECK_STATUS("Failed to get sensor modes");
  if (modes.empty())
  {
    std::cerr << "No sensor modes available\n";
    return -1;
  }
  Argus::SensorMode* mode = modes.front();
  // for (auto* m : modes)
  // {
  //   Argus::ISensorMode* iSensorMode = Argus::interface_cast<Argus::ISensorMode>(m);
  //   std::cerr << iSensorMode->getFrameDurationRange().min() << ", ";
  //   std::cerr << iSensorMode->getFrameDurationRange().max() << "\n";
  //   if (iSensorMode->getFrameDurationRange().min() == 33333334
  //       && iSensorMode->getFrameDurationRange().max() == 66666672)
  //   {
  //     mode = m;
  //     break;
  //   }
  // }
  Argus::ISensorMode* iSensorMode = Argus::interface_cast<Argus::ISensorMode>(mode);
  CHECK_NULL(iSensorMode, "Failed to get sensor mode interface");

  // Create capture session
  captureSession =
    Argus::UniqueObj<Argus::CaptureSession>(iProvider->createCaptureSession(devices, &status));
  CHECK_STATUS_OR_NULL(captureSession, "Failed to create capture session");
  iCaptureSession = Argus::interface_cast<Argus::ICaptureSession>(captureSession);
  CHECK_NULL(iCaptureSession, "Failed to get capture session interface");

  eventProvider = Argus::interface_cast<Argus::IEventProvider>(captureSession);
  CHECK_NULL(iCaptureSession, "Failed to get event provider interface");
  std::vector<Argus::EventType> eventTypes;
  eventTypes.push_back(Argus::EVENT_TYPE_CAPTURE_COMPLETE);
  eventTypes.push_back(Argus::EVENT_TYPE_ERROR);
  eventTypes.push_back(Argus::EVENT_TYPE_CAPTURE_STARTED);
  queue = Argus::UniqueObj<Argus::EventQueue>(eventProvider->createEventQueue(eventTypes, &status));
  CHECK_STATUS_OR_NULL(captureSession, "Failed to create event queue");
  iQueue = Argus::interface_cast<Argus::IEventQueue>(queue);
  CHECK_NULL(iQueue, "Failed to get event queue interface");

  // Configure output stream
  outputStreamSettings = Argus::UniqueObj<Argus::OutputStreamSettings>(
    iCaptureSession->createOutputStreamSettings(Argus::STREAM_TYPE_EGL, &status));
  CHECK_STATUS_OR_NULL(outputStreamSettings, "Failed to create output stream settings");
  Argus::IOutputStreamSettings* iOutputStreamSettings =
    Argus::interface_cast<Argus::IOutputStreamSettings>(outputStreamSettings);
  CHECK_NULL(iOutputStreamSettings, "Failed to get output stream settings interface");
  Argus::IEGLOutputStreamSettings* iEGLOuputStreamSettings =
    Argus::interface_cast<Argus::IEGLOutputStreamSettings>(outputStreamSettings);
  CHECK_NULL(iEGLOuputStreamSettings, "Failed to get EGL output stream settings interface");
  if (!iEGLOuputStreamSettings->supportsOutputStreamFormat(mode, Argus::PIXEL_FMT_YCbCr_420_888))
  {
    std::cerr << "PIXEL_FMT_YCbCr_420_888 format not supported\n";
    return -1;
  }
  status = iEGLOuputStreamSettings->setPixelFormat(Argus::PIXEL_FMT_YCbCr_420_888);
  CHECK_STATUS("Failed to set pixel format");
  status = iEGLOuputStreamSettings->setResolution(iSensorMode->getResolution());
  CHECK_STATUS("Failed to set resolution");
  status = iEGLOuputStreamSettings->setMetadataEnable(true);
  CHECK_STATUS("Failed to enable metadata");

  // Create output streams
  for (const auto& device : devices)
  {
    iOutputStreamSettings->setCameraDevice(device);
    Argus::UniqueObj<Argus::OutputStream> outputStream(
      iCaptureSession->createOutputStream(outputStreamSettings.get(), &status));
    CHECK_STATUS_OR_NULL(outputStream, "Failed to create output stream");
    streams.push_back(std::move(outputStream));
  }

  // Create request
  request = Argus::UniqueObj<Argus::Request>(
    iCaptureSession->createRequest(Argus::CAPTURE_INTENT_PREVIEW, &status));
  CHECK_STATUS_OR_NULL(request, "Failed to create request");
  Argus::IRequest* iRequest = Argus::interface_cast<Argus::IRequest>(request);
  CHECK_NULL(iEGLOuputStreamSettings, "Failed to get request interface");
  Argus::ISourceSettings* iSourceSettings =
    Argus::interface_cast<Argus::ISourceSettings>(iRequest->getSourceSettings());
  CHECK_NULL(iEGLOuputStreamSettings, "Failed to get source settings interface");

  // Enable output streams
  for (const auto& stream : streams)
  {
    iRequest->enableOutputStream(stream.get());
  }

  // Set sensor mode
  status = iSourceSettings->setSensorMode(mode);
  CHECK_STATUS("Failed to set sensor mode");
  // std::cerr << iSensorMode->getFrameDurationRange().min() << ", ";
  // std::cerr << iSensorMode->getFrameDurationRange().max() << "\n";
  // status = iSourceSettings->setFrameDurationRange(Argus::Range<uint64_t>(33333334, 33333334));
  status = iSourceSettings->setFrameDurationRange(iSensorMode->getFrameDurationRange());
  CHECK_STATUS("Failed to set frame duration range");

  // Disable all post-processing
  Argus::IDenoiseSettings* denoiseSettings = Argus::interface_cast<Argus::IDenoiseSettings>(request);
  CHECK_NULL(denoiseSettings, "Failed to get denoise settings interface");
  status = denoiseSettings->setDenoiseMode(Argus::DENOISE_MODE_OFF);
  CHECK_STATUS("Failed to disable denoise");
  status = denoiseSettings->setDenoiseStrength(0.0f);
  CHECK_STATUS("Failed to disable denoise");
  Argus::IEdgeEnhanceSettings* edgeEnhanceSettings =
    Argus::interface_cast<Argus::IEdgeEnhanceSettings>(request);
  CHECK_NULL(edgeEnhanceSettings, "Failed to get edge enhance settings interface");
  status = edgeEnhanceSettings->setEdgeEnhanceMode(Argus::EDGE_ENHANCE_MODE_OFF);
  CHECK_STATUS("Failed to disable edge enhancement");
  status = edgeEnhanceSettings->setEdgeEnhanceStrength(0.0f);
  CHECK_STATUS("Failed to disable edge enhancement");
  for (const auto& stream : streams)
  {
    Argus::IStreamSettings* settings =
      Argus::interface_cast<Argus::IStreamSettings>(iRequest->getStreamSettings(stream.get()));
    CHECK_NULL(edgeEnhanceSettings, "Failed to get stream settings interface");
    settings->setPostProcessingEnable(false);
  }

  // Set auto exposure on, and exposure time/gain limits
  Argus::IAutoControlSettings* iAutoControlSettings =
    Argus::interface_cast<Argus::IAutoControlSettings>(iRequest->getAutoControlSettings());
  CHECK_NULL(edgeEnhanceSettings, "Failed to get auto control interface");
  status = iAutoControlSettings->setAeMode(Argus::AE_MODE_ON);
  CHECK_STATUS("Failed to enable auto exposure");
  status = iAutoControlSettings->setAeLock(false);
  CHECK_STATUS("Failed to disable auto exposure lock");
  {
    Argus::Range<uint64_t> range = iSourceSettings->getExposureTimeRange();
    // range.max() = 8000000;
    status = iSourceSettings->setExposureTimeRange(Argus::Range<uint64_t>(range));
    CHECK_STATUS("Failed to set exposure time range");
  }
  {
    Argus::Range<float> range = iSourceSettings->getGainRange();
    // range.max() = 8.0f;
    status = iSourceSettings->setGainRange(Argus::Range<float>(range));
    CHECK_STATUS("Failed to set gain range");
  }

  std::cerr << "<<< open() END\n";

  return 0;
}

int start()
{
  std::cerr << "<<< start() BEGIN\n";

  Argus::Status status{Argus::STATUS_OK};

  // Create frame consumers
  for (const auto& stream : streams)
  {
    Argus::UniqueObj<EGLStream::FrameConsumer> consumer(
      EGLStream::FrameConsumer::create(stream.get(), &status));
    CHECK_STATUS_OR_NULL(consumer, "Failed to create EGL stream consumer");
    EGLStream::IFrameConsumer* iConsumer = Argus::interface_cast<EGLStream::IFrameConsumer>(consumer);
    CHECK_NULL(iConsumer, "Failed to get EGL frame consumer interface");
    consumers.push_back(std::move(consumer));
    consumerData.push_back(ConsumerData{iConsumer, -1, nullptr});

    SensorData s;
    s.stats.reset(new SensorStats{});
    sensorData.emplace_back(std::move(s));
  }

  // Request repeat capture
  status = iCaptureSession->repeat(request.get());
  CHECK_STATUS("Failed to repeat request");

  // Wait until streams are connected
  for (const auto& stream : streams)
  {
    Argus::IEGLOutputStream* iStream = Argus::interface_cast<Argus::IEGLOutputStream>(stream);
    CHECK_NULL(iStream, "Failed to get EGL stream interface");
    status = iStream->waitUntilConnected(60'000'000'000ull);
    CHECK_STATUS("Failed to connect to stream");
  }

  // Start capture thread
  running.store(true);
  draining.store(false);
  captureThread = std::thread(
    []()
    {
      Argus::Status status{Argus::STATUS_OK};

      int timeout_count = 0;
      int drain_count = 0;
      const int max_timeout_count = 5;

      while (running.load())
      {
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
#if 0
        status = eventProvider->waitForEvents(queue.get(), 1500000000);
        if (status != Argus::STATUS_OK)
        {
          std::cerr << "Failed to get Argus events: " << status << "\n";
          // continue;
        }

        if (iQueue->getSize() == 0)
        {
          std::cerr << "Argus event queue is empty\n";
          // continue;
        }

        const Argus::Event* event = iQueue->getEvent(iQueue->getSize() - 1);
        if (!event)
        {
          std::cerr << "Argus event is null\n";
          // continue;
        }
        else
        {
          const Argus::IEvent* iEvent = Argus::interface_cast<const Argus::IEvent>(event);
          if (!iEvent)
          {
            std::cerr << "Argus event interface is null\n";
            // continue;
          }
          else
          {
            if (iEvent->getEventType() == Argus::EVENT_TYPE_ERROR)
            {
              const Argus::IEventError* iEventError =
                Argus::interface_cast<const Argus::IEventError>(event);
              status = iEventError->getStatus();
              std::cerr << "Argus error event: " << status << "\n";
              unrecoverable_error.store(-1);
              // break;
            }
          }
        }

        for (size_t i = 0; i < consumerData.size(); ++i)
        {
          auto& s = sensorData[i];
#if 0
          {
            float seconds = time_since_boot_s();
            std::cerr << "consumer" << i << ": " << s.stats->numSamples << " [" << seconds << "]"
                      << "\n";
          }
#endif
          auto& consumer = consumerData[i];

          EGLStream::IFrameConsumer* iConsumer = consumer.iConsumer;

        // Try to acquire a frame
#if 0
          std::cerr << "acquireFrame BEG: " << time_since_boot_s() << "\n";
#endif
          EGLStream::Frame* frame = iConsumer->acquireFrame(1'000'000'000ull, &status);
#if 0
          std::cerr << "acquireFrame END: " << time_since_boot_s() << "\n";
#endif

          if (frame)
          {
            auto* f = Argus::interface_cast<EGLStream::IArgusCaptureMetadata>(frame);
            if (f && f->getMetadata())
            {
              Argus::ICaptureMetadata* iMetadata =
                Argus::interface_cast<Argus::ICaptureMetadata>(f->getMetadata());
              std::cerr << "" << iMetadata->getCaptureId() << "\n";
            }
          }

          if (Argus::STATUS_OK != status || !frame)
          {
            if (status == Argus::Status::STATUS_TIMEOUT)
            {
              if (draining.load())
              {
                ++drain_count;
                std::cerr << i << " Draining...[" << drain_count << "]\n";
                if (frame)
                {
                  Argus::interface_cast<EGLStream::IFrame>(frame)->releaseFrame();
                  frame = nullptr;
                }
                continue;
              }
              else
              {
                std::cerr << i << " Failed to acquire a frame because of consumer timeout\n";
                ++timeout_count;
                if (timeout_count >= max_timeout_count)
                {
                  std::cerr << "Max number of timeouts reached\n";
                  unrecoverable_error.store(-1);
                  if (frame)
                  {
                    Argus::interface_cast<EGLStream::IFrame>(frame)->releaseFrame();
                  }
#if 0
                return;
#else
                  continue;
#endif
                }
                else
                {
                  if (frame)
                  {
                    Argus::interface_cast<EGLStream::IFrame>(frame)->releaseFrame();
                    frame = nullptr;
                  }
                  continue;
                }
              }
            }
            else
            {
              std::cerr << "Failed to acquire a frame: " << status << "\n";
              unrecoverable_error.store(-1);
              if (frame)
              {
                Argus::interface_cast<EGLStream::IFrame>(frame)->releaseFrame();
              }
              return;
            }
          }

          EGLStream::IFrame* iFrame = Argus::interface_cast<EGLStream::IFrame>(frame);
          assert(iFrame);
          EGLStream::Image* eglImage = iFrame->getImage();
          assert(eglImage);
          EGLStream::IImage2D* iImage2D = Argus::interface_cast<EGLStream::IImage2D>(eglImage);
          assert(iImage2D);
          EGLStream::NV::IImageNativeBuffer* iNativeBuffer =
            Argus::interface_cast<EGLStream::NV::IImageNativeBuffer>(eglImage);
          assert(iNativeBuffer);

          // Create and map NvBuffer if needed
          const auto& size = iImage2D->getSize(0);
          if (consumer.fd < 0)
          {
            consumer.fd =
              iNativeBuffer->createNvBuffer(size, NVBUF_COLOR_FORMAT_YUV420, NVBUF_LAYOUT_PITCH);
            if (consumer.fd < 0)
            {
              std::cerr << "Failed to create NvBuffer\n";
              iFrame->releaseFrame();
              return;
            }
            if (NvBufSurfaceFromFd(consumer.fd, (void**)(&consumer.nvBufSurface)) != 0)
            {
              std::cerr << "Failed to map NvBuffer\n";
              unrecoverable_error.store(-1);
              iFrame->releaseFrame();
              return;
            }
          }

          // Copy data
          status = iNativeBuffer->copyToNvBuffer(consumer.fd);
          if (Argus::STATUS_OK != status)
          {
            std::cerr << "Failed to copy NvBuffer\n";
            unrecoverable_error.store(-1);
            iFrame->releaseFrame();
            return;
          }

          // virtual uint32_t getCaptureId() const = 0;

          // Access metadata
          Argus::CaptureMetadata* captureMetadata =
            Argus::interface_cast<EGLStream::IArgusCaptureMetadata>(frame)->getMetadata();
          assert(captureMetadata);
          Argus::ICaptureMetadata* iMetadata =
            Argus::interface_cast<Argus::ICaptureMetadata>(captureMetadata);
          assert(iMetadata);
          uint64_t timestamp = iMetadata->getSensorTimestamp();

          /// @note Here we would copy the data to our actual buffer and for
          /// example put it in a shared queue
          /// @note Assume image pitch == width and no special alignment
          /// requirements
          {
#if 1
            // if (!s.data || ((s.width * s.height) < (size.width() * size.height())))
            {
              s.data.reset(new uint8_t[size.width() * size.height()]);
              s.width = size.width();
              s.height = size.height();
            }
            const int ret = NvBufSurface2Raw(
              consumer.nvBufSurface, 0, 0, size.width(), size.height(), s.data.get());
            if (ret < 0)
            {
              std::cerr << "Failed to copy NvBuffer: " << ret << "\n";
              unrecoverable_error.store(-1);
              iFrame->releaseFrame();
              return;
            }
#endif
            s.timestamp = timestamp;
            s.stats->ping(std::chrono::nanoseconds(s.timestamp));
          }

          // Release captured frame
          iFrame->releaseFrame();
        }
#endif
      }
    });

  std::cerr << "<<< start() END\n";

  return 0;
}

int stop()
{
  std::cerr << "<<< stop() BEGIN\n";

  Argus::Status status{Argus::STATUS_OK};

  auto stop_capture_thread = []()
  {
    // Stop capture thread
    running.store(false);
    if (captureThread.joinable())
    {
      captureThread.join();
    }
  };

#if 0
  std::cerr << "<<< stop_capture_thread() PRE cancelRequests/stopRepeat\n";
  stop_capture_thread();
#endif

  draining.store(true);

  // Cancel pending requests
  status = iCaptureSession->cancelRequests();
  CHECK_STATUS_NO_EXIT("Failed to cancel requests");

  // Wait for idle
  auto ret = iCaptureSession->stopRepeat();
  std::cerr << "stopRepeat [" << ret.min() << "," << ret.max() << "]\n";

#if 1
  std::cerr << "waitForIdle BEG: " << time_since_boot_s() << "\n";
  status = iCaptureSession->waitForIdle(30'000'000'000ull);
  std::cerr << "waitForIdle END: " << time_since_boot_s() << "\n";
  CHECK_STATUS_NO_EXIT("Failed to wait for idle capture");
#endif

#if 1
  std::cerr << "<<< stop_capture_thread() POST cancelRequests/stopRepeat\n";
  stop_capture_thread();
#endif

#if 0
  std::cerr << "waitForIdle BEG: " << time_since_boot_s() << "\n";
  status = iCaptureSession->waitForIdle(10'000'000'000ull);
  std::cerr << "waitForIdle BEG: " << time_since_boot_s() << "\n";
  CHECK_STATUS_NO_EXIT("Failed to wait for idle capture");
#endif

  // Destroy consumers
  for (auto& consumer : consumerData)
  {
    if (consumer.nvBufSurface)
    {
      NvBufSurfaceDestroy(consumer.nvBufSurface);
    }
  }
  consumers.clear();
  consumerData.clear();
  sensorData.clear();

  std::cerr << "<<< stop() END\n";

  return 0;
}

int close()
{
  std::cerr << "<<< close() BEGIN\n";

  eventProvider = nullptr;
  iCaptureSession = nullptr;
  iQueue = nullptr;

  std::cerr << __LINE__ << "\n";
  queue.reset();
  std::cerr << __LINE__ << "\n";
  request.reset();
  std::cerr << __LINE__ << "\n";
  streams.clear();
  outputStreamSettings.reset();
  std::cerr << __LINE__ << "\n";
  captureSession.reset();
  std::cerr << __LINE__ << "\n";
  provider.reset();

  std::cerr << "<<< close() END\n";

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
    std::cerr << "Failed to open cameras\n";
    return -1;
  }

  const auto tBegin = SensorStats::Clock::now();
  auto dT = tBegin - tBegin;
  if (start() != 0)
  {
    std::cerr << "Failed to start cameras\n";
    return -1;
  }

  int run_for_s = -1;
  if (argc > 1)
  {
    run_for_s = std::stoi(argv[1]);
  }

  std::cerr << ">>> Camera runner started, press Ctrl-C to stop" << std::endl;
  if (run_for_s > 0)
  {
    std::cerr << ">>> (Will stop after " << run_for_s << " seconds )" << std::endl;
  }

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
    if (unrecoverable_error.load() != 0)
    {
      std::cerr << ">>> Unrecoverable error!" << std::endl;
      break;
    }

    const auto tNow = SensorStats::Clock::now();
    dT = tNow - tBegin;

    if (run_for_s > 0 && dT >= std::chrono::seconds(run_for_s))
    {
      std::cerr << ">>> " << run_for_s << " seconds elapsed. Stopping..." << std::endl;
      break;
    }

    std::cerr << "Uptime: " << fmt_time(dT) << "\n";
    for (size_t i = 0; i < sensorData.size(); ++i)
    {
      const auto& s = *sensorData[i].stats;
      std::cerr << "cam" << i << ": " << s.numSamples << " ("
                << fmt_time(s.timestamp.load() - tBegin) << ") - " << std::fixed
                << std::setprecision(1) << s.fps << "fps\n";
    }
    std::cerr << std::flush;
    std::this_thread::sleep_for(std::chrono::seconds(1U));
  }
  std::cerr << std::endl;

  int ec_run = unrecoverable_error.load();

  int ec_stop = stop();
  if (ec_stop != 0)
  {
    std::cerr << "Failed to stop cameras\n";
  }

  std::cerr << ">>> Camera runner stopped" << std::endl;

  int ec_close = close();
  if (ec_close != 0)
  {
    std::cerr << "Failed to close cameras\n";
  }

  if (ec_run != 0)
  {
    return ec_run;
  }

  if (ec_stop != 0)
  {
    return ec_stop;
  }

  if (ec_close != 0)
  {
    return ec_close;
  }

  return 0;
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
