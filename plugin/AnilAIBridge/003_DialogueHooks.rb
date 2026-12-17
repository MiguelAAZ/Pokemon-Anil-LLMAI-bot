#===============================================================================
# Anil AI Bridge - Dialogue & Choice Hooks
#===============================================================================

module AnilAIBridge
  @active_message = nil
  @active_choices = nil
  @recent_messages = []

  def self.active_message
    @active_message
  end

  def self.active_choices
    @active_choices
  end

  def self.recent_messages
    @recent_messages
  end

  def self.strip_text_tags(str)
    return "" if str.nil?
    s = str.to_s.dup
    s = s.force_encoding("UTF-8") if s.encoding.name != "UTF-8"
    s.gsub!(/\\pn/i, ($player&.name || "Player"))
    s.gsub!(/\\pm/i, ($player ? "#{$player.money}$" : "0$"))
    s.gsub!(/\\n/i, "\n")
    s.gsub!(/\\sign\[([^\]]*)\]/i, '\1')
    s.gsub!(/\\(?:c|c2|f|ff|ts|me|se|wt|wtnp|ch|w|l|v)\[[^\]]*\]/i, "")
    s.gsub!(/\\[0-9a-f]{8}/i, "")
    s.gsub!(/<icon=[^>]*>/i, "")
    s.gsub!(/<\/?(?:b|i|u|ac|ar|al|outln|outln2|fs|fn|o|r|c2?|c3?)(?:=[^>]*)?>/i, "")
    s.gsub!(/\\(?:b|r|pg|pog|g|cn|pt|wd|wm|op|cl|wu|sh|\.|\\|\||\!|\^)/i, "")
    s.gsub!(/[\x00-\x08\x0B\x0C\x0E-\x1F]/, "")
    s.strip
  rescue Exception
    str.to_s
  end

  def self.push_message(raw_text)
    clean = strip_text_tags(raw_text)
    @active_message = clean
    unless clean.empty?
      @recent_messages << clean
      @recent_messages.shift while @recent_messages.length > 20
    end
  end

  def self.clear_message
    @active_message = nil
  end

  def self.set_choices(commands, cmd_if_cancel = 0, default_cmd = 0)
    return if commands.nil?
    @active_choices = {
      "commands" => commands.map { |c| strip_text_tags(c.to_s) },
      "default"  => default_cmd.to_i,
      "cancel"   => cmd_if_cancel.to_i
    }
  end

  def self.clear_choices
    @active_choices = nil
  end

  def self.install_dialogue_hooks
    return if @dialogue_hooks_installed
    @dialogue_hooks_installed = true

    if Kernel.method_defined?(:pbMessageDisplay) || Kernel.private_method_defined?(:pbMessageDisplay)
      Kernel.module_eval do
        unless method_defined?(:anil_ai_orig_pbMessageDisplay) || private_method_defined?(:anil_ai_orig_pbMessageDisplay)
          alias_method :anil_ai_orig_pbMessageDisplay, :pbMessageDisplay
          def pbMessageDisplay(msgwindow, message, letterbyletter = true, commandProc = nil, &block)
            AnilAIBridge.push_message(message)
            begin
              anil_ai_orig_pbMessageDisplay(msgwindow, message, letterbyletter, commandProc, &block)
            ensure
              AnilAIBridge.clear_message
            end
          end
          module_function :pbMessageDisplay
        end
      end
    elsif Object.method_defined?(:pbMessageDisplay) || Object.private_method_defined?(:pbMessageDisplay)
      Object.class_eval do
        unless method_defined?(:anil_ai_orig_pbMessageDisplay) || private_method_defined?(:anil_ai_orig_pbMessageDisplay)
          alias_method :anil_ai_orig_pbMessageDisplay, :pbMessageDisplay
          private :anil_ai_orig_pbMessageDisplay
          def pbMessageDisplay(msgwindow, message, letterbyletter = true, commandProc = nil, &block)
            AnilAIBridge.push_message(message)
            begin
              anil_ai_orig_pbMessageDisplay(msgwindow, message, letterbyletter, commandProc, &block)
            ensure
              AnilAIBridge.clear_message
            end
          end
          private :pbMessageDisplay
        end
      end
    end

    [:pbShowCommands, :pbShowCommandsWithHelp].each do |sym|
      if Kernel.respond_to?(sym, true) && (Kernel.method_defined?(sym) || Kernel.private_method_defined?(sym) || Kernel.singleton_class.method_defined?(sym))
        if Kernel.singleton_class.method_defined?(sym)
          Kernel.singleton_class.class_eval do
            orig = :"anil_ai_orig_#{sym}"
            unless method_defined?(orig)
              alias_method orig, sym
              if sym == :pbShowCommands
                define_method(sym) do |msgwindow, commands = nil, cmdIfCancel = 0, defaultCmd = 0, &block|
                  AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                  begin
                    send(orig, msgwindow, commands, cmdIfCancel, defaultCmd, &block)
                  ensure
                    AnilAIBridge.clear_choices
                  end
                end
              else
                define_method(sym) do |msgwindow, commands, help, cmdIfCancel = 0, defaultCmd = 0, &block|
                  AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                  begin
                    send(orig, msgwindow, commands, help, cmdIfCancel, defaultCmd, &block)
                  ensure
                    AnilAIBridge.clear_choices
                  end
                end
              end
            end
          end
        end
        if Kernel.method_defined?(sym) || Kernel.private_method_defined?(sym)
          Kernel.module_eval do
            orig = :"anil_ai_orig_#{sym}"
            unless method_defined?(orig) || private_method_defined?(orig)
              alias_method orig, sym
              if sym == :pbShowCommands
                define_method(sym) do |msgwindow, commands = nil, cmdIfCancel = 0, defaultCmd = 0, &block|
                  AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                  begin
                    send(orig, msgwindow, commands, cmdIfCancel, defaultCmd, &block)
                  ensure
                    AnilAIBridge.clear_choices
                  end
                end
              else
                define_method(sym) do |msgwindow, commands, help, cmdIfCancel = 0, defaultCmd = 0, &block|
                  AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                  begin
                    send(orig, msgwindow, commands, help, cmdIfCancel, defaultCmd, &block)
                  ensure
                    AnilAIBridge.clear_choices
                  end
                end
              end
              module_function sym
            end
          end
        end
      elsif Object.method_defined?(sym) || Object.private_method_defined?(sym)
        Object.class_eval do
          orig = :"anil_ai_orig_#{sym}"
          unless method_defined?(orig) || private_method_defined?(orig)
            alias_method orig, sym
            private orig
            if sym == :pbShowCommands
              define_method(sym) do |msgwindow, commands = nil, cmdIfCancel = 0, defaultCmd = 0, &block|
                AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                begin
                  send(orig, msgwindow, commands, cmdIfCancel, defaultCmd, &block)
                ensure
                  AnilAIBridge.clear_choices
                end
              end
            else
              define_method(sym) do |msgwindow, commands, help, cmdIfCancel = 0, defaultCmd = 0, &block|
                AnilAIBridge.set_choices(commands, cmdIfCancel, defaultCmd)
                begin
                  send(orig, msgwindow, commands, help, cmdIfCancel, defaultCmd, &block)
                ensure
                  AnilAIBridge.clear_choices
                end
              end
            end
            private sym
          end
        end
      end
    end
  rescue Exception => e
    AnilAIBridge.log("install_dialogue_hooks error: #{e.class}: #{e.message}")
  end
end

AnilAIBridge.install_dialogue_hooks
