`timescale 1ns/1ps
`default_nettype none
// Stage C decision core only. No board pins or programmer. The prior history
// calibrator, acquisition of glyph IDs, noise and environment remain external.
// Offer -> choose station -> see glyph -> choose side -> receive consequence.
module carry(input wire clk,rst,input wire [1:0] op,input wire [23:0] data,
             output reg [1:0] phase,station,output reg answer,output wire [39:0] values);
  localparam OFFER=0, VIEW=1, FEEDBACK=2, CLEAR=3;
  reg [7:0] address;
  reg signed [2:0] assoc[0:255];
  reg signed [4:0] val[0:7];
  reg [1:0] last[0:1];reg [1:0] used;
  reg train,first,bank;reg [1:0] prior_j;reg signed [4:0] prior;
  reg [1:0] pending;reg [2:0] id0,id1;reg signed [1:0] save0,save1;
  wire [1:0] offset=data[4:3];wire env=data[1];
  wire [7:0] latency[0:3];wire [5:0] drive[0:3];
  genvar k;
  generate for(k=0;k<8;k=k+1)begin: read_values
    assign values[k*5+:5]=val[k];
  end endgenerate
  generate for(k=0;k<4;k=k+1)begin: race
    localparam [1:0] J=k;
    wire signed [4:0] boost=data[0] ? ((prior_j==J)?prior:5'sd0) : val[{env,J}];
    wire signed [6:0] u=$signed({3'b000,data[5+4*k+:4]});
    wire signed [6:0] current=7'sd12+u+$signed({{2{boost[4]}},boost})-((used[env]&&last[env]==J)?7'sd2:7'sd0);
    assign drive[k]=(current<3)?6'd3:(current>40)?6'd40:current[5:0];
    hh_latency hh(.drive(drive[k]),.latency(latency[k]));
  end endgenerate
  integer i;reg [1:0] best,idx;
  always @* begin
    best=offset;idx=offset;
    for(i=1;i<4;i=i+1)begin
      idx=offset+i[1:0];if(latency[idx]<latency[best]) best=idx;
    end
  end
  function signed [2:0] update;
    input reg signed [2:0] w;input reg y;
    begin if(y) update=w==3 ? w : w+3'sd1;
          else update=w== -3 ? w : w-3'sd1;end
  endfunction
  // Signed division truncates toward zero, including for a negative trace.
  function signed [4:0] settle;
    input reg signed [4:0] w; input reg signed [1:0] saving;
    reg signed [7:0] v;
    begin v=(w*3)/4+3*saving;
      if(v>9) settle=5'sd9;else if(v< -9) settle= -5'sd9;else settle=v[4:0];
    end
  endfunction
  wire [7:0] symbol={bank,station,data[4:0]};
  wire [7:0] shelf={1'b1,station,data[7:3]};
  wire [3:0] lesion={1'b0,data[8:6]};
  integer j;
  always @(posedge clk) begin
    if(rst)begin
      phase<=CLEAR;address<=0;station<=0;answer<=0;prior<=0;prior_j<=0;
      used<=0;last[0]<=0;last[1]<=0;pending<=0;id0<=0;id1<=0;save0<=0;save1<=0;
      train<=0;bank<=0;first<=0;
      for(j=0;j<8;j=j+1)val[j]<=0;
    end else case(phase)
      CLEAR:begin assoc[address]<=0;address<=address+1'b1;if(address==255)phase<=OFFER;end
      OFFER:if(op==1)begin
        // Only the first encounter is imposed. All other stations are selected here.
        train<=data[0];bank<=env;first<=data[2];station<=data[2]?offset:best;phase<=VIEW;
      end
      VIEW:if(op==2)begin
        address<=symbol;
        if(station==3)answer<=0;
        else if(lesion[station]||assoc[symbol]==0)answer<=data[5];
        else answer<=!assoc[symbol][2];
        phase<=FEEDBACK;
      end
      FEEDBACK:if(op==3)begin
        if(train)begin
          if(station!=3)assoc[address]<=update(assoc[address],data[0]);
          if(first)begin prior_j<=station;prior<=data[5:1];end
        end else begin
          if(!bank && station!=3 && data[2])assoc[shelf]<=update(assoc[shelf],data[8]);
          if(pending[1])val[id1]<=settle(val[id1],save1);
          pending<={pending[0],1'b1};id1<=id0;id0<={bank,station};save1<=save0;save0<=data[1:0];
          last[bank]<=station;used[bank]<=1;
        end
        phase<=OFFER;
      end
    endcase
  end
endmodule
`default_nettype wire
