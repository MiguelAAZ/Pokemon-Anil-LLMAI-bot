#===============================================================================
# Anil AI Bridge - Virtual Input Injector
#===============================================================================

module AnilAIBridge
  @virtual_keys = {}
  @button_map_cache = nil

  def self.button_map
    return @button_map_cache if @button_map_cache
    map = {}
    candidates = {
      "UP"       => :UP,
      "DOWN"     => :DOWN,
      "LEFT"     => :LEFT,
      "RIGHT"    => :RIGHT,
      "USE"      => :USE,
      "C"        => :C,
      "BACK"     => :BACK,
      "B"        => :B,
      "ACTION"   => :ACTION,
      "A"        => :A,
      "JUMPUP"   => :JUMPUP,
      "JUMPDOWN" => :JUMPDOWN,
      "SPECIAL"  => :SPECIAL,
      "AUX1"     => :AUX1,
      "AUX2"     => :AUX2,
      "X"        => :X,
      "Y"        => :Y,
      "Z"        => :Z,
      "L"        => :L,
      "R"        => :R
    }
    candidates.each do |name, const_sym|
      if Input.const_defined?(const_sym)
        map[name] = Input.const_get(const_sym)
      end
    end
    @button_map_cache = map
  end

  def self.resolve_button(name)
    key = name.to_s.strip.upcase
    button_map[key]
  end

  def self.press_button(name, frames = 4)
    btn = resolve_button(name)
    return false if btn.nil?
    count = frames.to_i
    count = 1 if count < 1
    count = 120 if count > 120
    @virtual_keys[btn] = { remaining: count, age: 0 }
    true
  end

  def self.hold_buttons(names, frames = 4)
    return false unless names.is_a?(Array) && !names.empty?
    resolved = names.map { |n| resolve_button(n) }.compact
    return false if resolved.empty?
    count = frames.to_i
    count = 1 if count < 1
    count = 120 if count > 120
    resolved.each do |btn|
      @virtual_keys[btn] = { remaining: count, age: 0 }
    end
    true
  end

  def self.release_all
    @virtual_keys.clear
    true
  end

  def self.tick_input
    return if @virtual_keys.empty?
    @virtual_keys.delete_if { |_btn, state| state[:remaining] <= 0 }
    @virtual_keys.each_value do |state|
      state[:age] += 1
      state[:remaining] -= 1
    end
  end

  def self.key_pressed?(btn)
    state = @virtual_keys[btn]
    !state.nil?
  end

  def self.key_triggered?(btn)
    state = @virtual_keys[btn]
    !state.nil? && state[:age] == 1
  end

  def self.key_repeated?(btn)
    state = @virtual_keys[btn]
    return false if state.nil?
    age = state[:age]
    age == 1 || (age >= 15 && (age - 15) % 4 == 0)
  end

  def self.virtual_dir4
    return 2 if key_pressed?(Input::DOWN)
    return 4 if key_pressed?(Input::LEFT)
    return 6 if key_pressed?(Input::RIGHT)
    return 8 if key_pressed?(Input::UP)
    0
  end

  def self.virtual_dir8
    down  = key_pressed?(Input::DOWN)
    up    = key_pressed?(Input::UP)
    left  = key_pressed?(Input::LEFT)
    right = key_pressed?(Input::RIGHT)
    return 1 if down && left
    return 3 if down && right
    return 7 if up && left
    return 9 if up && right
    return 2 if down
    return 4 if left
    return 6 if right
    return 8 if up
    0
  end
end

module Input
  class << self
    unless method_defined?(:anil_ai_orig_update)
      alias anil_ai_orig_update update
      alias anil_ai_orig_press? press?
      alias anil_ai_orig_trigger? trigger?
      alias anil_ai_orig_repeat? repeat?
      alias anil_ai_orig_dir4 dir4
      alias anil_ai_orig_dir8 dir8

      def update
        anil_ai_orig_update
        begin
          AnilAIBridge.tick_input
          AnilAIBridge.poll_network if AnilAIBridge.respond_to?(:poll_network)
        rescue Exception => e
          AnilAIBridge.log("Input.update hook error: #{e.class}: #{e.message}")
        end
      end

      def press?(button)
        return true if AnilAIBridge.key_pressed?(button)
        anil_ai_orig_press?(button)
      end

      def trigger?(button)
        return true if AnilAIBridge.key_triggered?(button)
        anil_ai_orig_trigger?(button)
      end

      def repeat?(button)
        return true if AnilAIBridge.key_repeated?(button)
        anil_ai_orig_repeat?(button)
      end

      def dir4
        v = AnilAIBridge.virtual_dir4
        return v if v != 0
        anil_ai_orig_dir4
      end

      def dir8
        v = AnilAIBridge.virtual_dir8
        return v if v != 0
        anil_ai_orig_dir8
      end
    end
  end
end
