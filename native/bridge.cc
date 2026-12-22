// Narrow C ABI for OpenSpiel. No game rules and no access to the full state
// from Python. The model sees only one player's ObservationTensor and legal UIDs.
#include <algorithm>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include "open_spiel/spiel.h"
#include "open_spiel/spiel_utils.h"

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

using open_spiel::State;
namespace {
thread_local std::string last_error;
void on_error(const std::string& msg) { throw std::runtime_error(msg); }

template <class F> int protect(F f) noexcept {
  try {
    return f();
  } catch (const std::exception& e) {
    last_error = e.what();
  } catch (...) {
    last_error = "OpenSpiel failure";
  }
  return -100;
}
}  // namespace

API const char* os_error() { return last_error.c_str(); }
API int os_create(State** out) {
  return protect([&] {
    static const auto game = [] {
      open_spiel::SetErrorHandler(on_error);
      return open_spiel::LoadGame(
          "hanabi(players=2,seed=1,random_start_player=false,observation_type=card_knowledge)");
    }();
    *out = game->NewInitialState().release();
    return game->ObservationTensorSize();
  });
}
API void os_free(State* state) { delete state; }
API int os_player(const State* s) {
  return protect([&] { return s->CurrentPlayer(); });
}
API int os_score(const State* s) {
  return protect([&] { return static_cast<int>(s->Returns().at(0)); });
}
API int os_observe(const State* s, int player, uint8_t* out, int size) {
  return protect([&] {
    if (player != 0 && player != 1) throw std::invalid_argument("Invalid seat");
    const auto obs = s->ObservationTensor(player);
    if (obs.size() != size) throw std::length_error("Unexpected observation size");
    std::copy(obs.begin(), obs.end(), out);
    return size;
  });
}
API int os_actions(const State* s, int* out, double* probs, int capacity) {
  return protect([&] {
    int n = 0;
    if (s->IsChanceNode()) {
      for (auto [a, p] : s->ChanceOutcomes()) {
        if (n >= capacity) throw std::length_error("Too many chance outcomes");
        out[n] = static_cast<int>(a);
        probs[n++] = p;
      }
    } else {
      for (auto a : s->LegalActions()) {
        if (n >= capacity) throw std::length_error("Too many actions");
        out[n++] = static_cast<int>(a);
      }
    }
    return n;
  });
}
API int os_apply(State* s, int action) {
  return protect([&] {
    auto legal = s->LegalActions();
    if (std::find(legal.begin(), legal.end(), action) == legal.end())
      throw std::invalid_argument("Illegal action");
    s->ApplyAction(action);
    return s->CurrentPlayer();
  });
}
