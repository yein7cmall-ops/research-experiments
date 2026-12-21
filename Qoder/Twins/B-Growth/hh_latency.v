// Simplified HH: first spike at dt=0.025, or 241 if absent in 240 steps.
module hh_latency(input wire [5:0] drive, output reg [7:0] latency);
    always @* begin
        case (drive)
            6'd0:  latency = 8'd241;
            6'd1:  latency = 8'd241;
            6'd2:  latency = 8'd170;
            6'd3:  latency = 8'd106;
            6'd4:  latency = 8'd82;
            6'd5:  latency = 8'd68;
            6'd6:  latency = 8'd59;
            6'd7:  latency = 8'd53;
            6'd8:  latency = 8'd48;
            6'd9:  latency = 8'd44;
            6'd10: latency = 8'd41;
            6'd11: latency = 8'd38;
            6'd12: latency = 8'd36;
            6'd13: latency = 8'd34;
            6'd14: latency = 8'd32;
            6'd15: latency = 8'd30;
            6'd16: latency = 8'd29;
            6'd17: latency = 8'd28;
            6'd18: latency = 8'd27;
            6'd19: latency = 8'd26;
            6'd20: latency = 8'd25;
            6'd21: latency = 8'd24;
            6'd22: latency = 8'd23;
            6'd23: latency = 8'd23;
            6'd24: latency = 8'd22;
            6'd25: latency = 8'd22;
            6'd26: latency = 8'd21;
            6'd27: latency = 8'd20;
            6'd28: latency = 8'd20;
            6'd29: latency = 8'd20;
            6'd30: latency = 8'd19;
            6'd31: latency = 8'd19;
            6'd32: latency = 8'd18;
            6'd33: latency = 8'd18;
            6'd34: latency = 8'd18;
            6'd35: latency = 8'd17;
            6'd36: latency = 8'd17;
            6'd37: latency = 8'd17;
            6'd38: latency = 8'd16;
            6'd39: latency = 8'd16;
            6'd40: latency = 8'd16;
            default: latency = 8'd241;
        endcase
    end
endmodule
