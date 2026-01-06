#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <iomanip>
#include <iostream>

template <class T, size_t N>
class CircularBuffer
{
public:
  constexpr size_t capacity() const { return N; }

  void push(const T& val)
  {
    T cp(val);
    this->push(std::move(cp));
  }

  void push(T&& val)
  {
    m_data[m_head] = std::move(val);

    if (m_full)
    {
      m_tail = (m_tail + 1) % N;
    }

    m_head = (m_head + 1) % N;

    m_full = (m_head == m_tail);
  }

  T& peek()
  {
    if (empty())
    {
      throw std::out_of_range("Empty buffer");
    }

    return m_data[m_tail];
  }

  const T& peek() const
  {
    if (empty())
    {
      throw std::out_of_range("Empty buffer");
    }

    return m_data[m_tail];
  }

  void pop()
  {
    if (empty())
    {
      throw std::out_of_range("Empty buffer");
    }

    /// @note dtor not called until someone pushes enough to replace this
    /// element
    m_full = false;
    m_tail = (m_tail + 1) % N;
  }

  void clear()
  {
    m_head = m_tail;
    m_full = false;
  }

  bool empty() const { return (!m_full && (m_head == m_tail)); }

  bool full() const { return m_full; }

  size_t size() const
  {
    if (m_full)
    {
      return N;
    }

    if (m_head >= m_tail)
    {
      return m_head - m_tail;
    }

    return N + m_head - m_tail;
  }

private:
  std::array<T, N> m_data;

  size_t m_head{0};
  size_t m_tail{0};
  bool m_full{false};
};

class SensorStats
{
public:
  using Clock = std::chrono::system_clock;
  static constexpr size_t MeanFpsWindow = 64;

  /// These won't be atomic with each other, but for this use case we don't care
  std::atomic<uint64_t> numSamples{0};
  std::atomic<Clock::time_point> timestamp{Clock::time_point{std::chrono::milliseconds{0}}};
  std::atomic<float> fps{0.0};

  void ping(std::chrono::nanoseconds tNext)
  {
    timestamp.store(Clock::now());
    const auto n = numSamples.fetch_add(1);
    if (n > 0)
    {
      using ms_f64 = std::chrono::duration<double, std::milli>;
      const double dt = std::chrono::duration_cast<ms_f64>((tNext - tPrev)).count();
      periods.push(dt);
      cumPeriod += dt;

      if (periods.full())
      {
        cumPeriod -= periods.peek();
      }

      fps.store(1000.0 * double(periods.size()) / cumPeriod);
    }
    tPrev = tNext;
  }

private:
  std::chrono::nanoseconds tPrev{0};
  CircularBuffer<double, MeanFpsWindow> periods;
  double cumPeriod{0.0};
};